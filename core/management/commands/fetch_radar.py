import json
import os
import urllib.error
import urllib.request

from django.core.management.base import BaseCommand

from core.models import Post, User

HN_TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{item_id}.json"

DEFAULT_KEYWORDS = (
    "ai",
    "llm",
    "sqlite",
    "django",
    "htmx",
    "python",
    "rust",
    "open source",
    "pricing",
    "release",
    "changelog",
    "claude",
    "gemini",
    "gpt",
    "local",
    "self-host",
    "postgres",
    "linux",
    "agent",
)

DEMO_SIGNALS = [
    {
        "post_type": Post.TYPE_EXP,
        "title": "SQLite WAL 模式在单机 Web 社区中的实测压测笔记",
        "url": "https://sqlite.org/wal.html",
        "body_md": "雷达初筛灵感：官方 WAL 文档与并发读优化要点，适合实测后补充成经验贴。",
    },
    {
        "post_type": Post.TYPE_SHOW,
        "title": "Litestream：把单机 SQLite 每秒增量同步到对象存储",
        "url": "https://litestream.io/",
        "body_md": "雷达初筛灵感：几乎零成本实现 SQLite 灾备，换 VPS 五分钟原地复活。",
    },
    {
        "post_type": Post.TYPE_EXP,
        "title": "HTMX 2.0 极简局部刷新模式速查",
        "url": "https://htmx.org/docs/",
        "body_md": "雷达初筛灵感：不碰 Node/Webpack，用 4 个 HTML 属性搞定高频交互。",
    },
]


def _http_get_json(url: str, timeout: int = 10):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "budingu-radar/0.1 (+https://budingu.com)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _summarize_with_llm(title: str, url: str, score: int) -> str:
    """
    Optional one-sentence Chinese summary via any OpenAI-compatible endpoint.
    Configure RADAR_LLM_API_KEY, RADAR_LLM_BASE_URL, RADAR_LLM_MODEL in env.
    Falls back cleanly when unset.
    """
    api_key = os.environ.get("RADAR_LLM_API_KEY", "").strip()
    if not api_key:
        return f"HN 雷达初筛（{score} pts）：待站长补一句人味短评后发布。"

    base_url = os.environ.get("RADAR_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("RADAR_LLM_MODEL", "gpt-4o-mini")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "你是开发者社区编辑，用一句不超过 60 字的简洁中文说明这条技术动态为何值得关注。",
            },
            {
                "role": "user",
                "content": f"标题：{title}\n链接：{url}\nHN 分数：{score}",
            },
        ],
        "max_tokens": 120,
        "temperature": 0.3,
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError):
        return f"HN 雷达初筛（{score} pts）：LLM 摘要暂不可用，请手动审校。"


class Command(BaseCommand):
    help = "抓取外部技术/开源/降价信号，写入 is_draft=True 的 Post 草稿箱供站长在 /admin 审校。"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=8, help="最多入库草稿数（默认 8）")
        parser.add_argument("--min-score", type=int, default=120, help="HN 最低分数阈值（默认 120）")
        parser.add_argument("--author", type=str, default="radar", help="草稿归属用户名（默认 radar）")
        parser.add_argument("--dry-run", action="store_true", help="只打印候选条目，不写入数据库")
        parser.add_argument(
            "--seed-demo",
            action="store_true",
            help="离线写入 3 条演示草稿，便于本地测试 /admin 审校闭环",
        )

    def _get_or_create_author(self, username: str) -> User:
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "pixel_icon": "spark",
                "working_on": "每天早起巡检全网降价与开源信号",
                "invite_quota": 0,
            },
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
        return user

    def handle(self, *args, **options):
        limit = options["limit"]
        min_score = options["min_score"]
        dry_run = options["dry_run"]
        author = None if dry_run else self._get_or_create_author(options["author"])

        if options["seed_demo"]:
            created_count = 0
            for item in DEMO_SIGNALS[:limit]:
                if Post.objects.filter(url=item["url"]).exists():
                    continue
                if dry_run:
                    self.stdout.write(f"[DRY-RUN] {item['title']} -> {item['url']}")
                    created_count += 1
                    continue
                Post.objects.create(
                    post_type=item["post_type"],
                    author=author,
                    title=item["title"],
                    url=item["url"],
                    body_md=item["body_md"],
                    is_draft=True,
                )
                created_count += 1
            self.stdout.write(self.style.SUCCESS(f"完成演示草稿入库：{created_count} 条。"))
            return

        try:
            top_ids = _http_get_json(HN_TOP_URL)[:60]
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f"拉取 Hacker News 失败：{exc}"))
            return

        existing_urls = set(Post.objects.exclude(url="").values_list("url", flat=True))
        saved = 0

        for item_id in top_ids:
            if saved >= limit:
                break
            try:
                story = _http_get_json(HN_ITEM_URL.format(item_id=item_id), timeout=8)
            except Exception:
                continue

            if not story or story.get("type") != "story":
                continue
            url = (story.get("url") or "").strip()
            title = (story.get("title") or "").strip()
            score = int(story.get("score") or 0)
            if not url or not title or score < min_score or url in existing_urls:
                continue

            lower_title = title.lower()
            if not any(kw in lower_title for kw in DEFAULT_KEYWORDS):
                continue

            if lower_title.startswith("show hn:"):
                post_type = Post.TYPE_SHOW
            elif lower_title.startswith("ask hn:"):
                post_type = Post.TYPE_ASK
            else:
                post_type = Post.TYPE_EXP
            summary = _summarize_with_llm(title, url, score)

            if dry_run:
                self.stdout.write(f"[DRY-RUN] ({score} pts) [{post_type}] {title} -> {url}")
                saved += 1
                continue

            Post.objects.create(
                post_type=post_type,
                author=author,
                title=title[:160],
                url=url,
                body_md=f"{summary}\n\n来源讨论：https://news.ycombinator.com/item?id={item_id}",
                is_draft=True,
            )
            existing_urls.add(url)
            saved += 1
            self.stdout.write(f"已入草稿箱：{title}")

        self.stdout.write(self.style.SUCCESS(f"雷达巡检完成，新增待审草稿 {saved} 条。"))
