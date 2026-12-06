"""
用户管理 API — 管理员对用户的 CRUD 操作
"""
import re
import bcrypt
from flask import Blueprint, request, jsonify
from sqlalchemy.orm import Session
from nexmonitor.server.models import get_session_factory, User, Organization, BEIJING_TZ
from nexmonitor.server.api.auth import login_required

users_bp = Blueprint("users", __name__)


def _get_session() -> Session:
    return get_session_factory()()


def _require_admin():
    """检查当前请求用户是否为 admin，不是则返回 403"""
    user = getattr(request, "current_user", None)
    if not user or user.get("role") != "admin":
        return jsonify({"error": "仅管理员可执行此操作"}), 403
    return None


def _validate_password(password: str) -> str | None:
    """验证密码强度：12位以上，必须包含大写、小写、数字、特殊字符
    返回 None 表示通过，否则返回错误消息"""
    if len(password) < 12:
        return "密码至少12位"
    if not re.search(r"[A-Z]", password):
        return "密码必须包含大写字母"
    if not re.search(r"[a-z]", password):
        return "密码必须包含小写字母"
    if not re.search(r"\d", password):
        return "密码必须包含数字"
    if not re.search(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>\/?~`]", password):
        return "密码必须包含特殊字符(!@#$%^&*等)"
    return None


def _user_to_dict(user: User) -> dict:
    """将 User 对象转为字典"""
    def _fmt(dt):
        """将 datetime 转为北京时间 isoformat 字符串"""
        if not dt:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=BEIJING_TZ)
        else:
            dt = dt.astimezone(BEIJING_TZ)
        return dt.isoformat()

    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "org_id": user.org_id,
        "status": user.status,
        "must_change_password": bool(getattr(user, "must_change_password", False)),
        "created_at": _fmt(user.created_at),
        "updated_at": _fmt(user.updated_at),
    }


@users_bp.route("/", methods=["GET"])
@login_required
def list_users():
    """获取用户列表 (仅 admin)"""
    err = _require_admin()
    if err:
        return err

    session = _get_session()
    try:
        users = session.query(User).order_by(User.id).all()
        result = [_user_to_dict(u) for u in users]
        return jsonify(result)
    finally:
        session.close()


@users_bp.route("/", methods=["POST"])
@login_required
def create_user():
    """创建新用户 (仅 admin)"""
    err = _require_admin()
    if err:
        return err

    data = request.get_json()
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()

    if not username:
        return jsonify({"error": "用户名不能为空"}), 400
    pwd_err = _validate_password(password)
    if pwd_err:
        return jsonify({"error": pwd_err}), 400

    role = data.get("role", "viewer")
    if role not in ("admin", "operator", "viewer"):
        return jsonify({"error": "角色无效，可选: admin/operator/viewer"}), 400

    password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt())

    session = _get_session()
    try:
        exists = session.query(User).filter(User.username == username).first()
        if exists:
            return jsonify({"error": "用户名已存在"}), 409

        user = User(
            username=username,
            password_hash=password_hash.decode(),
            display_name=data.get("display_name") or username,
            email=data.get("email", ""),
            phone=data.get("phone", ""),
            role=role,
            org_id=data.get("org_id"),
            # 管理员设置的初始密码，要求用户首次登录后修改
            must_change_password=True,
        )
        session.add(user)
        session.commit()
        return jsonify({"message": "用户创建成功", "user": _user_to_dict(user)}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@users_bp.route("/<int:user_id>", methods=["PUT"])
@login_required
def update_user(user_id):
    """更新用户信息 (仅 admin)"""
    err = _require_admin()
    if err:
        return err

    data = request.get_json()
    session = _get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            return jsonify({"error": "用户不存在"}), 404

        # 不允许修改自己的角色（防止把自己降级）
        current_user_id = request.current_user.get("user_id")
        if user.id == current_user_id and data.get("role") and data["role"] != user.role:
            return jsonify({"error": "不能修改自己的角色"}), 400

        if "display_name" in data:
            user.display_name = data["display_name"]
        if "email" in data:
            user.email = data["email"]
        if "phone" in data:
            user.phone = data["phone"]
        if "role" in data and data["role"] in ("admin", "operator", "viewer"):
            if data["role"] != user.role:
                # 角色变更后旧 Token 失效，强制重新登录以加载新权限
                user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
            user.role = data["role"]
        if "org_id" in data:
            user.org_id = data["org_id"] or None

        session.commit()
        return jsonify({"message": "更新成功", "user": _user_to_dict(user)})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@users_bp.route("/<int:user_id>", methods=["DELETE"])
@login_required
def delete_user(user_id):
    """删除用户 (仅 admin，不能删除自己，不能删除 admin 用户)"""
    err = _require_admin()
    if err:
        return err

    current_user_id = request.current_user.get("user_id")
    if user_id == current_user_id:
        return jsonify({"error": "不能删除自己"}), 400

    session = _get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            return jsonify({"error": "用户不存在"}), 404

        if user.username == "admin":
            return jsonify({"error": "不能删除 admin 用户"}), 403

        session.delete(user)
        session.commit()
        return jsonify({"message": "用户已删除"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@users_bp.route("/<int:user_id>/password", methods=["PUT"])
@login_required
def change_password(user_id):
    """修改用户密码 (admin 可修改任何人，普通用户只能修改自己)"""
    data = request.get_json()
    new_password = (data.get("password") or "").strip()
    pwd_err = _validate_password(new_password)
    if pwd_err:
        return jsonify({"error": pwd_err}), 400

    current_user_id = request.current_user.get("user_id")
    current_role = request.current_user.get("role")

    # 非 admin 只能修改自己的密码
    if current_role != "admin" and user_id != current_user_id:
        return jsonify({"error": "无权修改他人密码"}), 403

    session = _get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            return jsonify({"error": "用户不存在"}), 404

        # 非 admin 需要验证旧密码
        if current_role != "admin":
            old_password = (data.get("old_password") or "").strip()
            if not old_password:
                return jsonify({"error": "请输入旧密码"}), 400
            if not bcrypt.checkpw(old_password.encode(), user.password_hash.encode()):
                return jsonify({"error": "旧密码错误"}), 400

        user.password_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
        # 管理员重置他人密码时要求对方首次登录后修改；修改自己密码则解除标记
        user.must_change_password = user_id != current_user_id
        # 自增 Token 版本，使该用户所有旧 Token 立即失效
        user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
        session.commit()
        return jsonify({"message": "密码修改成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@users_bp.route("/<int:user_id>/status", methods=["PUT"])
@login_required
def toggle_user_status(user_id):
    """启用/禁用用户 (仅 admin，不能禁用自己，不能禁用 admin 用户)"""
    err = _require_admin()
    if err:
        return err

    current_user_id = request.current_user.get("user_id")
    if user_id == current_user_id:
        return jsonify({"error": "不能禁用自己"}), 400

    data = request.get_json()
    new_status = data.get("status", "active")
    if new_status not in ("active", "disabled"):
        return jsonify({"error": "状态无效"}), 400

    session = _get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            return jsonify({"error": "用户不存在"}), 404

        if user.username == "admin":
            return jsonify({"error": "不能禁用 admin 用户"}), 403

        user.status = new_status
        if new_status == "disabled":
            # 禁用后旧 Token 立即失效
            user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
        session.commit()
        return jsonify({"message": f"用户已{'启用' if new_status == 'active' else '禁用'}", "status": new_status})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


# ============================================================
# 个人设置（当前登录用户自己的操作）
# ============================================================

@users_bp.route("/me", methods=["GET"])
@login_required
def get_my_profile():
    """获取当前用户自己的信息"""
    user_id = request.current_user.get("user_id")
    session = _get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            return jsonify({"error": "用户不存在"}), 404
        return jsonify(_user_to_dict(user))
    finally:
        session.close()


@users_bp.route("/me", methods=["PUT"])
@login_required
def update_my_profile():
    """当前用户修改自己的个人信息（显示名称、邮箱、电话）"""
    user_id = request.current_user.get("user_id")
    data = request.get_json()
    session = _get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            return jsonify({"error": "用户不存在"}), 404

        if "display_name" in data:
            user.display_name = data["display_name"]
        if "email" in data:
            user.email = data["email"]
        if "phone" in data:
            user.phone = data["phone"]

        session.commit()
        return jsonify({"message": "更新成功", "user": _user_to_dict(user)})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@users_bp.route("/me/password", methods=["PUT"])
@login_required
def change_my_password():
    """当前用户修改自己的密码（需验证旧密码）"""
    user_id = request.current_user.get("user_id")
    data = request.get_json()
    old_password = (data.get("old_password") or "").strip()
    new_password = (data.get("password") or "").strip()

    if not old_password:
        return jsonify({"error": "请输入旧密码"}), 400
    pwd_err = _validate_password(new_password)
    if pwd_err:
        return jsonify({"error": pwd_err}), 400

    session = _get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            return jsonify({"error": "用户不存在"}), 404

        if not bcrypt.checkpw(old_password.encode(), user.password_hash.encode()):
            return jsonify({"error": "旧密码错误"}), 400

        user.password_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
        user.must_change_password = False  # 已完成首次改密，解除强制改密标记
        # 自增 Token 版本，使旧 Token 立即失效
        user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
        session.commit()
        return jsonify({"message": "密码修改成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()
