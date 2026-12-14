# 参与贡献 · Contributing to Budingu

感谢你对 **布丁谷（budingu.com）** 源码的关注与支持！

布丁谷是一个为个人长期、低成本、自给自足维护而设计的极简技术社区。为了保持代码库轻盈、易读、零负担，在提交 Issue 或 Pull Request 前，请先了解本项目的**极简边界**。

## 非常欢迎的贡献

- Bug 修复与安全加固（XSS、CSRF、SQLite 并发边界、权限校验等）
- 无障碍访问、暗黑/亮色主题细节、移动端排版打磨
- 查询性能优化（消除 N+1、索引优化等）
- 补充单元测试或改进部署文档

## 暂不接受的方向（设计边界）

为了避免社区滑向臃肿与过度游戏化，以下方向**默认不合并**：

- 引入前端构建链（Node.js / Webpack / Vite / Tailwind 构建流程）或外部 CDN 依赖
- 引入重型中间件或额外服务依赖（如 Redis、Celery、Elasticsearch 等；坚持单体 + SQLite）
- 新增私信系统、积分商城、每日签到、全站刷榜/点赞踩踏机制
- 会显著增加个人维护成本的复杂插件架构

如果你计划做较大的改动，建议先开一个 Issue 简单对齐思路，避免白费功夫。

## 本地开发与提交流程

```bash
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
python manage.py migrate
python manage.py test -v 2
```

提交 PR 前请确认：

1. `python manage.py check` 零警告；
2. `python manage.py test -v 2` 全部通过，并为新逻辑补充测试；
3. 未提交 `.env`、`db.sqlite3` 或任何个人隐私数据。
