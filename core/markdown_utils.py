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
MAX_SPOILERS_PER_RENDER = 30

# Split sanitized HTML into tags vs text chunks so we never touch attributes or code/pre blocks
_HTML_TOKEN_RE = re.compile(r"(<[^>]+>)")
_EMOTE_CODE_RE = re.compile(r":([a-z0-9_]{2,16}):")
_SPOILER_INLINE_RE = re.compile(r"\|\|([^\n|](?:[^\n]*?[^\n|])?)\|\|")
_BLOCK_CLOSE_TAGS = ("</p", "</li", "</td", "</th", "</blockquote", "</h1", "</h2", "</h3", "</h4")


def _replace_spoilers_in_sanitized_html(html: str) -> str:
    """Replace ||spoiler|| spans in sanitized HTML with click-to-reveal elements.

    Runs *after* nh3.clean() so user-supplied HTML remains strictly stripped,
    skips <code>/<pre> blocks, and never breaks block-level DOM balance.
    """
    if "||" not in html:
        return html

    tokens = _HTML_TOKEN_RE.split(html)
    code_depth = 0
    pre_depth = 0
    in_spoiler = False
    rendered_count = 0
    open_span = (
        '<span class="spoiler" role="button" tabindex="0" '
        'title="点击显示 / 隐藏剧透内容" aria-expanded="false">'
    )
    out: list[str] = []

    for idx, tok in enumerate(tokens):
        if not tok:
            continue
        if tok.startswith("<") and tok.endswith(">"):
            lower = tok.lower()
            if in_spoiler and any(lower.startswith(tag) for tag in _BLOCK_CLOSE_TAGS):
                out.append("</span>")
                in_spoiler = False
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

        if code_depth > 0 or pre_depth > 0 or "||" not in tok:
            out.append(tok)
            continue

        if not in_spoiler:
            def _inline_sub(match: re.Match) -> str:
                nonlocal rendered_count
                if rendered_count >= MAX_SPOILERS_PER_RENDER:
                    return match.group(0)
                rendered_count += 1
                return f"{open_span}{match.group(1)}</span>"

            tok = _SPOILER_INLINE_RE.sub(_inline_sub, tok)

        if "||" not in tok:
            out.append(tok)
            continue

        # Handle spoilers spanning inline formatting tags (e.g. ||**answer**||)
        parts = tok.split("||")
        rebuilt: list[str] = [parts[0]]
        for seg_idx in range(1, len(parts)):
            if in_spoiler:
                rebuilt.append("</span>")
                in_spoiler = False
            else:
                # Only open if there is a closing || before the current block ends
                has_closer = seg_idx < len(parts) - 1
                if not has_closer and rendered_count < MAX_SPOILERS_PER_RENDER:
                    c_depth = code_depth
                    p_depth = pre_depth
                    for look in tokens[idx + 1 :]:
                        if not look:
                            continue
                        if look.startswith("<") and look.endswith(">"):
                            low = look.lower()
                            if any(low.startswith(tag) for tag in _BLOCK_CLOSE_TAGS):
                                break
                            if low.startswith("<code") and not low.startswith("</code"):
                                c_depth += 1
                            elif low.startswith("</code"):
                                c_depth = max(0, c_depth - 1)
                            elif low.startswith("<pre") and not low.startswith("</pre"):
                                p_depth += 1
                            elif low.startswith("</pre"):
                                p_depth = max(0, p_depth - 1)
                        elif c_depth == 0 and p_depth == 0 and "||" in look:
                            has_closer = True
                            break
                if has_closer and rendered_count < MAX_SPOILERS_PER_RENDER:
                    rendered_count += 1
                    rebuilt.append(open_span)
                    in_spoiler = True
                else:
                    rebuilt.append("||")
            rebuilt.append(parts[seg_idx])
        out.append("".join(rebuilt))

    if in_spoiler:
        out.append("</span>")
    return "".join(out)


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
    """Render Markdown to strictly sanitized HTML via markdown-it-py + nh3, then expand spoilers & pixel emotes."""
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
    with_spoilers = _replace_spoilers_in_sanitized_html(cleaned)
    return mark_safe(_replace_emotes_in_sanitized_html(with_spoilers))
