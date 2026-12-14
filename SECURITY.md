# 安全策略 · Security Policy

## 漏洞反馈

如果你在布丁谷（`budingu.com`）源码中发现安全漏洞（例如 XSS、CSRF、权限绕过、注入或邀请/限频机制缺陷），**请不要直接提交公开 Issue**，以免在修复前被恶意利用。

请通过 GitHub 仓库的 **Security Advisories（Private vulnerability reporting）** 私密提交，或直接联系站点管理员说明复现步骤与影响范围。我们会在确认后尽快修复并致谢。

## 自托管生产部署安全清单

如果你基于本源码自行部署，上线前请务必确认以下事项：

1. **强制设置强随机密钥**：将 `DJANGO_DEBUG=0`，并通过环境变量注入至少 32 位的随机 `DJANGO_SECRET_KEY`（例如 `python -c "import secrets; print(secrets.token_urlsafe(50))"`）。生产模式下若沿用默认占位符，应用将拒绝启动。
2. **正确配置域名与 HTTPS**：配置 `DJANGO_ALLOWED_HOSTS` 与 `DJANGO_CSRF_TRUSTED_ORIGINS`，并在 Caddy / Nginx 前置启用 HTTPS。
3. **保护 SQLite 数据库文件**：确保 `db.sqlite3`（含 `wal`/`shm` 文件）位于不可被 Web 直接访问的目录，权限最小化，并配置 Litestream 或定时加密备份。
4. **切勿提交敏感文件**：不要将 `.env`、`db.sqlite3` 或任何真实 API Key 提交至代码仓库。
