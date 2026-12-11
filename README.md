# 布丁谷 · budingu.com

基于 **Django + SQLite (WAL) + HTMX** 的极简开发者社区：单应用（`core`）、零前端构建链（无 Node/Webpack）、仅 6 个核心 Python 依赖，开箱自带审核后台与冷启动情报抓取闭环。

## 技术栈与核心机制

- **核心依赖（6 个）**：`django`、`django-htmx`、`whitenoise`、`markdown-it-py`、`nh3`、`gunicorn`
- **SQLite 生产调优**：[core/apps.py](core/apps.py) 在数据库连接时自动开启 `WAL`、`synchronous=NORMAL`、`busy_timeout=5000`、`cache_size=-20000`、`foreign_keys=ON`
- **核心模型（[core/models.py](core/models.py)）**：
  - `User`（公开邀请树 `invited_by`、邀请额度、16×16 像素信物、`working_on`）
  - `InviteCode` & `KnockRequest`（双轨入谷：老成员发码 + 敲门审核一键发码）
  - `Post`（双流解耦：`is_promoted` / `is_draft`，重力公式排序）
  - `Comment`（代码层硬锁最多两级嵌套、Ask 帖楼主「帮了大忙」印章、站长静默折叠）
  - `Reaction`（仅保留正向「感谢」与「收藏」）
- **4 处精准 HTMX 交互**：感谢/收藏像素图标点亮、二级内联回复框、楼主「帮了大忙」印章、站长隐形 `[推上首页]` / `[静默折叠]`

## 本地快速启动

```bash
# 1. 创建环境并安装依赖
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt

# 2. 初始化数据库与站长账号
python manage.py migrate
python manage.py createsuperuser

# 3. （可选）写入 3 条冷启动演示草稿，去 /admin 体验审校发布
python manage.py fetch_radar --seed-demo

# 4. 启动本地服务
python manage.py runserver
```

访问：
- 首页精选：`http://127.0.0.1:8000/`
- 最新流：`http://127.0.0.1:8000/latest/`
- 敲门申请：`http://127.0.0.1:8000/knock/`
- 审核后台：`http://127.0.0.1:8000/admin/`

## 生产部署参考

`deploy/` 目录下提供了完整的 \$5 VPS 部署模板：
- `deploy/Caddyfile`：自动 HTTPS 反向代理
- `deploy/budingu.service`：systemd + Gunicorn（3 sync workers）
- `deploy/litestream.yml`：Litestream 每秒增量同步 `db.sqlite3` 到 Cloudflare R2
- `deploy/cron.example`：每日早间自动执行 `fetch_radar`
