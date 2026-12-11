from django.utils.safestring import mark_safe
from markdown_it import MarkdownIt
import nh3

_md = MarkdownIt("commonmark", {"breaks": True, "linkify": False, "html": False}).enable(
    ["strikethrough", "table"]
)

ALLOWED_TAGS = {
    "p",
    "br",
    "strong",
    "em",
    "del",
    "code",
    "pre",
    "blockquote",
    "ul",
    "ol",
    "li",
    "a",
    "hr",
    "h1",
    "h2",
    "h3",
    "h4",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}

ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "code": {"class"},
}


def render_markdown(text: str) -> str:
    """Render Markdown to strictly sanitized HTML via markdown-it-py + nh3."""
    if not text:
        return ""
    raw_html = _md.render(text)
    cleaned = nh3.clean(
        raw_html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
    )
    return mark_safe(cleaned)
