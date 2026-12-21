"""Turn Markdown into plain text for places that cannot show formatting."""

import html
import re

import markdown


def plain(text: str, limit: int | None = None, keep_lines: bool = False) -> str:
    """Strip Markdown to plain text.

    `keep_lines` keeps paragraph and list breaks (for calendar descriptions);
    otherwise everything is one line, cut at `limit` characters on a word.
    """
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    rendered = markdown.markdown(text, extensions=["extra"])
    rendered = re.sub(r"<li[^>]*>", "- ", rendered)
    rendered = re.sub(r"</(p|li|h\d|ul|ol)>|<br\s*/?>", "\n", rendered)
    stripped = html.unescape(re.sub(r"<[^>]+>", "", rendered))
    lines = [line.strip() for line in stripped.splitlines()]
    if keep_lines:
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        return re.sub(r"(- [^\n]*)\n\n(?=- )", r"\1\n", text)
    flat = " ".join(line for line in lines if line)
    if limit and len(flat) > limit:
        flat = flat[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "\u2026"
    return flat
