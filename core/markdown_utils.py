import re

from django.utils.safestring import mark_safe
from markdown_it import MarkdownIt
import nh3

from .emotes import EMOTE_MAP, EMOTE_VERSION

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

MAX_EMOTES_PER_RENDER = 12

# Split sanitized HTML into tags vs text chunks so we never touch attributes or code/pre blocks
_HTML_TOKEN_RE = re.compile(r"(<[^>]+>)")
_EMOTE_CODE_RE = re.compile(r":([a-z0-9_]{2,16}):")


def _replace_emotes_in_sanitized_html(html: str) -> str:
    """Replace allowlisted :emote: shortcodes with crisp pixel <img> tags.

    Runs *after* nh3.clean() so arbitrary <img> tags remain strictly forbidden,
    and skips everything inside <code> and <pre> blocks.
    """
    if ":" not in html:
        return html

    tokens = _HTML_TOKEN_RE.split(html)
    code_depth = 0
    pre_depth = 0
    rendered_count = 0
    out: list[str] = []

    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("<") and tok.endswith(">"):
            lower = tok.lower()
            if lower.startswith("<code") and not lower.startswith("</code"):
                code_depth += 1
            elif lower.startswith("</code"):
                code_depth = max(0, code_depth - 1)
            elif lower.startswith("<pre") and not lower.startswith("</pre"):
                pre_depth += 1
            elif lower.startswith("</pre"):
                pre_depth = max(0, pre_depth - 1)
            out.append(tok)
            continue

        if code_depth > 0 or pre_depth > 0 or rendered_count >= MAX_EMOTES_PER_RENDER or ":" not in tok:
            out.append(tok)
            continue

        def _sub(match: re.Match) -> str:
            nonlocal rendered_count
            emote_id = match.group(1)
            spec = EMOTE_MAP.get(emote_id)
            if spec is None or rendered_count >= MAX_EMOTES_PER_RENDER:
                return match.group(0)
            rendered_count += 1
            label = spec["label"]
            return (
                f'<img class="px-emote" src="/emotes/{emote_id}.svg?v={EMOTE_VERSION}" '
                f'alt=":{emote_id}:" title="{label} (:{emote_id}:)" '
                'width="20" height="20" loading="lazy">'
            )

        out.append(_EMOTE_CODE_RE.sub(_sub, tok))

    return "".join(out)


def render_markdown(text: str) -> str:
    """Render Markdown to strictly sanitized HTML via markdown-it-py + nh3, then expand pixel emotes."""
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
    return mark_safe(_replace_emotes_in_sanitized_html(cleaned))
