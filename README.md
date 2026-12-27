# 布丁谷 · budingu.com

**一个邀请制产品开发小社区** —— 一个基于 **Django + SQLite (WAL) + HTMX** 构建的极简独立创作者社区。

布丁谷致力于用极低的运行成本、纯文本界面与高信噪比的自运转机制，让一台普通 VPS 和一个人就能长期、稳定地维护一个「高真人浓度」的技术交流小山谷。

- **单体极简**：单 Django 应用（`core`）、零前端构建链（无 Node / Webpack）、零外部 CDN，HTMX 本地托管。
- **仅 6 个核心 Python 依赖**：`django`、`django-htmx`、`whitenoise`、`markdown-it-py`、`nh3`、`gunicorn`。
- **生产级 SQLite**：连接时自动开启 `WAL`、`synchronous=NORMAL`、`busy_timeout=5000`、`cache_size=-20000`、`foreign_keys=ON`。

---

## 核心功能与社区机制

### 1. 内容流与纯自动排序
- **极简统一帖子流**：不强行区分版块或主题分类，所有分享、复盘与提问汇聚在一条纯净信息流中；要求正文 ≥ 30 字并勾选真人原创承诺，可选附带作品/参考链接，禁止纯裸链灌水。
- **平等节奏**：所有正式成员每日发帖上限统一为 `1` 篇、回复不限（评论带防洪流限频）；主评平铺，子回复代码层硬锁最多两级，所有帖子楼主均可为有价值的回复点亮「帮了大忙」印章。
- **公开透明的线性热度排序与自动过滤**：
  - 首页按公开公式自动排序：`热度分 = (热茶数 + 1) ÷ (发布小时数 + 2)`，无隐藏权重（收藏仅归个人管理，不影响排序），不设人工推上首页特权。
  - 只保留正向反馈（递「热茶」与「收藏」），禁止给自己递热茶，无踩无算法焦虑。
  - 社区自动过滤（`PostFlag`）：L3「布丁老农」可对硬广/AI 灌水帖静默 `[标记]`，累计 `2` 次自动降权 ×0.2，累计 `3` 次自动隐藏（管理员可在后台豁免误伤）。

### 2. 四级信任阶梯（L0 → L3）与邀请经济
采用「老成员邀请树 + 敲门申请（`/knock/`）」双轨准入，上级邀请关系在 `/tree/` 公开可见：

- **L0 布丁新客**（可选静默期，冷启动期默认 `NEW_MEMBER_SILENT_HOURS=0` 关闭，成熟后可设为 `24` 开启）：静默期内仅可在 **谷口沙盒（`/sandbox/`，每小时自动擦除超 24h 内容）** 发言；主区可阅读与收藏，暂不能发帖、回复或递热茶。
- **L1 布丁小农**：正式入住成员（冷启动期注册即生效），主区每日可发 1 篇帖子、回复不限、可递热茶与收藏。
- **L2 布丁耕者**：正式入住满 `10` 天 + 收获至少 `5` 位不同谷民热茶 → 解锁邀请权（统一持码上限 `1` 枚）。
  - 单码 `24` 小时有效（敲门审批发码 `72` 小时有效），超时未用或手动「作废」均不扣额度；
  - **伯乐返码**：受邀朋友成为活跃谷民（满 7 天、至少 3 个活跃日、送出 ≥ 3 杯热茶且发言无违规），系统立即补回 1 枚额度；
  - **15 天兜底补码**：若受邀人暂未活跃，距上次发码满 15 天且本人近期有活跃时自动补回 1 枚。
- **L3 布丁老农**：正式入住满 `30` 天 + 累计收获 ≥ `30` 杯热茶（来自至少 `10` 位不同谷民）+ 无违规记录 → 解锁社区 `[标记]` 自动过滤权限（1 票）与个人主页 **「我的作品」展柜**。
- **公平限时追责**：若受邀账号在入谷 `30` 天内违规被封，邀请人不被封号，仅自动进入 `30` 天发码冷静期（到期自动恢复）；超过 30 天不株连。严禁有偿买卖或公开转售邀请码，一经查实买卖双方同步封禁。

### 3. 轻量视觉与人情味细节
- **昼夜主题切换**：零闪烁首屏主题注入 + 纯 CSS 变量双主题。
- **四季像素绿枫树徽标**：随月份自动切换春/秋/冬像素枫树图标（支持 `?season=` 预览）。
- **极简个人主页（`/u/<username>/`）**：类 HN 居中单卡片，展示角色与实际贡献级别、热茶往来、邀请人、L3 作品展柜及帖子/回应链接。

---

## 本地快速启动

需要 Python `>= 3.11`（推荐使用 [uv](https://docs.astral.sh/uv/)）：

```bash
# 1. 克隆项目并安装依赖
git clone https://github.com/bnfan/budingu.git
cd budingu
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt

# 2. （可选）查看可配置的环境变量模板
cp .env.example .env

# 3. 初始化数据库并创建站长账号
python manage.py migrate
python manage.py createsuperuser

# 4. （可选）生成 3 条演示草稿到后台审校箱
python manage.py fetch_radar --seed-demo

# 5. 启动本地开发服务器
python manage.py runserver
```

本地访问：
- 首页：`http://127.0.0.1:8000/`
- 最新：`http://127.0.0.1:8000/latest/`
- 回应：`http://127.0.0.1:8000/comments/`
- 沙盒：`http://127.0.0.1:8000/sandbox/`
- 家族树：`http://127.0.0.1:8000/tree/`
- 敲门入谷：`http://127.0.0.1:8000/knock/`
- 审核后台：`http://127.0.0.1:8000/admin/`

运行全部测试：

```bash
python manage.py check && python manage.py test -v 2
```

---

## 环境变量配置

所有信任门槛、频率限制与安全配置均支持通过环境变量覆盖，详见 [.env.example](.env.example)。

生产环境（`DJANGO_DEBUG=0`）必须配置至少 32 位的随机 `DJANGO_SECRET_KEY`，否则应用将拒绝启动：

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

---

## 生产部署参考（单台 $5 VPS）

`deploy/` 目录提供了开箱即用的轻量部署模板：

- `deploy/Caddyfile`：Caddy 自动 HTTPS 与 gzip/zstd 压缩反向代理
- `deploy/budingu.service`：systemd + Gunicorn（3 sync workers）
- `deploy/litestream.yml`：Litestream 每秒增量备份 `db.sqlite3` 到 Cloudflare R2
- `deploy/cron.example`：定时清理 24h 沙盒（`cleanup_sandbox`）与冷启动雷达草稿抓取（`fetch_radar`）

部署前别忘了执行静态文件收集：

```bash
python manage.py collectstatic --noinput
```

---

## 贡献与开源协议

- 欢迎提交 Bug 修复与克制的体验优化，提交前请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。
- 安全漏洞请遵循 [SECURITY.md](SECURITY.md) 私密反馈。
- 本项目基于 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) 协议发布。
