"""
认证 API - JWT Token 管理
"""
import datetime
import threading
import time
import bcrypt
import jwt
from flask import Blueprint, request, jsonify
from config.settings import get_config
from nexmonitor.server.models import User

config = get_config()
auth_bp = Blueprint("auth", __name__)

# 登录失败计数（进程内，多实例部署需改用共享存储）
_login_failures: dict = {}
_login_lock = threading.Lock()


def _client_ip() -> str:
    """获取客户端IP（兼容反向代理）"""
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "-"


def _login_key(username: str):
    return (_client_ip(), username)


def _check_login_locked(key) -> int:
    """返回剩余锁定秒数，0 表示未锁定"""
    now = time.time()
    with _login_lock:
        failures = _login_failures.get(key) or []
        failures = [t for t in failures if now - t < config.LOGIN_LOCK_SECONDS]
        if not failures:
            _login_failures.pop(key, None)
            return 0
        _login_failures[key] = failures
        if len(failures) >= config.LOGIN_MAX_ATTEMPTS:
            return max(int(config.LOGIN_LOCK_SECONDS - (now - failures[0])) + 1, 1)
    return 0


def _record_login_failure(key):
    with _login_lock:
        _login_failures.setdefault(key, []).append(time.time())


def _clear_login_failures(key):
    with _login_lock:
        _login_failures.pop(key, None)


def generate_token(user_id: int, username: str, role: str,
                   must_change_password: bool = False, token_version: int = 0) -> str:
    """生成JWT Token"""
    payload = {
        "user_id": user_id,
        "username": username,
        "role": role,
        # 强制改密标记写入 Token，前端刷新后仍能据此拦截
        "must_change_password": bool(must_change_password),
        # Token 版本号：改密/禁用/角色变更后自增，使旧 Token 失效
        "ver": int(token_version or 0),
        "exp": datetime.datetime.now() + datetime.timedelta(seconds=config.JWT_ACCESS_TOKEN_EXPIRES),
        "iat": datetime.datetime.now(),
    }
    return jwt.encode(payload, config.JWT_SECRET_KEY, algorithm="HS256")


def verify_token(token: str) -> dict:
    """验证JWT Token"""
    try:
        payload = jwt.decode(
            token, config.JWT_SECRET_KEY, algorithms=["HS256"],
            options={"verify_iat": False},
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise ValueError("Token已过期")
    except jwt.InvalidTokenError:
        raise ValueError("Token无效")


def login_required(f):
    """JWT认证装饰器"""
    from functools import wraps

    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        if not token:
            return jsonify({"error": "未提供认证Token"}), 401
        try:
            payload = verify_token(token)
        except ValueError as e:
            return jsonify({"error": str(e)}), 401

        # 校验账户状态与 Token 版本，改密/禁用后旧 Token 立即失效
        from nexmonitor.server.models import get_session_factory
        session = get_session_factory()()
        try:
            user = session.query(User).filter(User.id == payload.get("user_id")).first()
            if not user:
                return jsonify({"error": "账户不存在"}), 401
            if user.status != "active":
                return jsonify({"error": "账户已被禁用"}), 401
            if int(getattr(user, "token_version", 0) or 0) != int(payload.get("ver", 0) or 0):
                return jsonify({"error": "登录凭证已失效，请重新登录"}), 401
            # 以数据库当前值为准，确保组织范围/角色变更后立即生效
            payload["role"] = user.role
            payload["org_id"] = user.org_id
        finally:
            session.close()

        request.current_user = payload
        return f(*args, **kwargs)

    return decorated


def role_required(*roles):
    """角色鉴权装饰器：仅允许指定角色访问，需放在 login_required 之下"""
    from functools import wraps

    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            user = getattr(request, "current_user", None)
            if not user or user.get("role") not in roles:
                return jsonify({"error": "权限不足"}), 403
            return f(*args, **kwargs)

        return decorated

    return decorator


def _audit_login(action: str, user_id, username: str, detail: str = "", status_code: int = None):
    """记录登录审计"""
    from nexmonitor.server.services.audit_service import record
    record(
        user_id=user_id, username=username, action=action,
        method="POST", path=request.path, status_code=status_code,
        ip=_client_ip(), detail=detail,
    )


@auth_bp.route("/login", methods=["POST"])
def login():
    """用户登录"""
    from nexmonitor.server.models import get_session_factory

    data = request.get_json()
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username or not password:
        return jsonify({"error": "用户名和密码不能为空"}), 400

    key = _login_key(username)
    locked = _check_login_locked(key)
    if locked > 0:
        _audit_login("login_locked", None, username, f"锁定中，剩余{locked}秒", status_code=429)
        resp = jsonify({"error": f"登录失败次数过多，请 {locked} 秒后重试"})
        resp.headers["Retry-After"] = str(locked)
        return resp, 429

    # 先取出所需字段并关闭会话，避免后续审计写入时数据库被读锁占用
    SessionLocal = get_session_factory()
    session = SessionLocal()
    user_info = None
    try:
        user = session.query(User).filter(User.username == username).first()
        if user:
            user_info = {
                "id": user.id,
                "username": user.username,
                "display_name": user.display_name,
                "role": user.role,
                "org_id": user.org_id,
                "password_hash": user.password_hash,
                "status": user.status,
                "must_change_password": bool(getattr(user, "must_change_password", False)),
                "token_version": int(getattr(user, "token_version", 0) or 0),
            }
    finally:
        session.close()

    if not user_info or not bcrypt.checkpw(password.encode(), user_info["password_hash"].encode()):
        _record_login_failure(key)
        _audit_login("login_failed", user_info["id"] if user_info else None, username, "用户名或密码错误", status_code=401)
        return jsonify({"error": "用户名或密码错误"}), 401

    if user_info["status"] != "active":
        _record_login_failure(key)
        _audit_login("login_failed", user_info["id"], username, "账户已被禁用", status_code=403)
        return jsonify({"error": "账户已被禁用"}), 403

    _clear_login_failures(key)

    token = generate_token(
        user_info["id"], user_info["username"], user_info["role"],
        must_change_password=user_info["must_change_password"],
        token_version=user_info["token_version"],
    )
    _audit_login("login_success", user_info["id"], username, "登录成功", status_code=200)
    return jsonify({
        "token": token,
        "user": {
            "id": user_info["id"],
            "username": user_info["username"],
            "display_name": user_info["display_name"],
            "role": user_info["role"],
            "org_id": user_info["org_id"],
            "must_change_password": user_info["must_change_password"],
        }
    })


@auth_bp.route("/register", methods=["POST"])
@login_required
@role_required("admin")
def register():
    """注册用户（仅admin可操作，禁止匿名注册/自助提权）"""
    from sqlalchemy.orm import Session
    from nexmonitor.server.models import get_session_factory
    # 复用用户模块的密码强度校验（避免循环导入，运行时再引入）
    from nexmonitor.server.api.users import _validate_password

    data = request.get_json()
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username:
        return jsonify({"error": "用户名不能为空"}), 400
    pwd_err = _validate_password(password)
    if pwd_err:
        return jsonify({"error": pwd_err}), 400

    role = data.get("role", "viewer")
    if role not in ("admin", "operator", "viewer"):
        return jsonify({"error": "角色无效，可选: admin/operator/viewer"}), 400

    password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt())

    SessionLocal = get_session_factory()
    session = SessionLocal()
    try:
        exists = session.query(User).filter(User.username == username).first()
        if exists:
            return jsonify({"error": "用户名已存在"}), 409

        user = User(
            username=username,
            password_hash=password_hash.decode(),
            display_name=data.get("display_name", username),
            email=data.get("email", ""),
            phone=data.get("phone", ""),
            role=role,
            org_id=data.get("org_id"),
            # 管理员设置的初始密码，要求用户首次登录后修改
            must_change_password=True,
        )
        session.add(user)
        session.commit()
        return jsonify({"message": "用户创建成功", "user_id": user.id}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()
