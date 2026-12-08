# NexMonitor

IT 基础设施集中监控平台，包含总部服务端、工厂采集 Agent、Web 管理界面。

- 技术栈：Python 3.11 + Flask + SQLAlchemy + APScheduler + SQLite；前端 React + Ant Design + Vite
- 支持资产监控、告警管理、网络拓扑、机房机柜监控、Agent 采集、操作审计
- 支持的设备类型：服务器、台式机、笔记本、路由器、交换机、防火墙、VPN 设备、打印机、存储、UPS、PDU、配线架、传感器、其他
- 台式机、笔记本与服务器同属“主机类资产”，支持 psutil 本地采集及 TCP、服务、进程、HTTP、WMI 监控
- 当前版本：1.0.0

## 获取代码

GitHub 仓库：https://github.com/cjsychen/nexmonitor

```bash
git clone https://github.com/cjsychen/nexmonitor.git
cd nexmonitor
```

仓库 Topics：`python`、`flask`、`monitoring`、`it-infrastructure`、`socketio`、`sqlite`、`agent`

> 集团 IT 基础设施集中监控平台：服务端 + 采集 Agent + Web 大屏，支持资产、告警、拓扑与操作审计。

## 默认管理员

| 项目 | 值 |
| --- | --- |
| 用户名 | `admin` |
| 密码 | `admin123` |

首次登录会**强制修改密码**后才能进入系统。新密码要求：至少 12 位，包含大写字母、小写字母、数字、特殊字符。

> 生产环境请勿继续使用默认密码。初始化后请立即登录修改。

## 机房监控

Web 端「机房监控」按“组织 → 机房 → 机柜 → U 位 → 资产”管理：

- 机房按组织创建，机柜用行列网格摆放在机房内
- 机柜默认 42U，U1 在底部，支持 1U/2U/4U 等设备上架
- 同一机柜内自动校验 U 位冲突，机柜页汇总在线/离线设备和活跃告警
- 仅 `admin` 可新建/编辑机房、机柜及上架下架；`operator`、`viewer` 只读

## 从源码运行

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
copy .env.example .env
```

按实际环境修改 `.env`，生产环境重点配置：

- `NEXMONITOR_SECRET` / `NEXMONITOR_JWT_SECRET`：必须替换为随机长字符串
- `NEXMONITOR_CORS_ORIGINS`：实际访问地址，如 `http://192.168.1.10:5000`
- `NEXMONITOR_SMTP_*` / `NEXMONITOR_NOTIFY_RECIPIENTS`：邮件告警。配置后可在告警中心点击“测试邮件通知”验证；没有真实邮箱时可参考 `.env.example` 的本地 SMTP 测试配置
- `NEXMONITOR_ALERT_ESCALATE_ENABLED`：告警自动升级开关，默认 `false`，事件等级始终与规则一致；设为 `true` 后超时未恢复或抖动过多会自动升一级
- `NEXMONITOR_REQUIRE_AGENT_SIGNATURE`：需要强制 Agent 签名时设为 `true`

### 3. 初始化数据库

```bash
python scripts/init_db.py
```

将自动创建表结构、默认组织（集团总部、工厂A/B/C）和管理员账户 `admin / admin123`。

### 4. 构建/启动前端

生产模式（由服务端内置静态文件提供）：

```bash
cd web
npm install
npm run build
```

开发模式（前端独立端口，API 代理到 5000）：

```bash
cd web
npm install
npm run dev
# 访问 http://localhost:3000
```

### 5. 启动服务端

```bash
python run_server.py run
```

或使用 Windows 托盘模式：

```bash
python -m nexmonitor.tray.server_tray
```

也可直接双击 `后台服务.bat`。启动后访问 `http://127.0.0.1:5000`。

## 运行测试

```bash
pip install pytest
python -m pytest tests -q
```

当前包含机房监控的 U 位校验、冲突检测、上架/移动/下架、机柜摘要、组织范围等单元测试。

## 启动工厂 Agent

先在 Web 端「Agent 管理」中注册 Agent，填写主机名和 IP 地址，取得 Agent Key。未注册或错误的 Key 会被服务端拒绝，Agent 不会启动。

```bash
python run_agent.py --server http://总部IP:5000 --key YOUR_AGENT_KEY
```

或使用托盘模式：

```bash
python -m nexmonitor.tray.agent_tray
```

也可直接双击 `采集Agent.bat`。

Agent 本地只需 `agent_config.json` 保存连接参数，监控目标由服务端统一下发，不再生成 `agent_config_{key}.json`。正常停止会立即显示离线，异常退出或断网约 75 秒后标记离线。

## 打包为 EXE

打包前必须先构建前端，确保 `nexmonitor/server/static/index.html` 存在：

```bash
cd web
npm run build

cd ..
python build/build_exe.py
```

产物位于 `dist/`：

- `dist/NexMonitor_Server.exe`：服务端
- `dist/NexMonitor_Agent.exe`：Agent

注意：EXE 使用其所在目录的 `nexmonitor.db`，与源码目录的数据库相互独立，首次运行会自动初始化。

## 健康检查

```
GET http://服务端IP:5000/api/v1/system/health
```

- `status=ok`：数据库、调度器、前端静态资源、磁盘空间均正常
- `status=degraded`：查看 `checks` 中的失败项

## 数据备份

```bash
python scripts/backup_db.py
# 默认备份到 backups/，保留最近 7 份

python scripts/backup_db.py D:\Backups 30
# 自定义备份目录与保留份数
```

## 重置数据库

```bash
# 1. 备份（可选但建议）
python scripts/backup_db.py

# 2. 停止服务端，删除数据库文件
del nexmonitor.db

# 3. 重新初始化
python scripts/init_db.py
```

重置后管理员恢复为 `admin / admin123`，所有业务数据清空。

## 安全说明

- 密码使用 bcrypt 哈希存储
- 登录失败次数限制：同一 IP + 用户名连续失败 5 次后锁定 5 分钟
- 修改密码、禁用账户、变更角色后，旧登录 Token 立即失效
- Agent 必须使用服务端已注册的 Agent Key；未注册或错误的 Key 会被拒绝启动和上报
- 管理类操作写入审计日志，管理员可在「操作审计」页面查询
- 以下内容不应提交到 Git（已在 `.gitignore` 中排除）：
  - `nexmonitor.db`、`backups/`（业务数据与密码哈希）
  - `.env`（密钥与邮箱密码）
  - `agent_config*.json`（Agent 运行配置）

## 项目结构

```
NexMonitor/
├─ config/                  # 配置与版本
├─ nexmonitor/
│  ├─ agent/                # 采集 Agent
│  ├─ common/               # 公共工具
│  ├─ server/               # 服务端（API、模型、服务、调度）
│  └─ tray/                 # Windows 托盘程序
├─ scripts/                 # 初始化、备份等运维脚本
├─ web/                     # 前端源码
├─ build/                   # 打包配置与脚本
├─ run_server.py            # 服务端入口
├─ run_agent.py             # Agent 入口
└─ 启动系统.txt              # 完整运维说明
```

更详细的部署、Agent 与运维说明见 [启动系统.txt](启动系统.txt)。
