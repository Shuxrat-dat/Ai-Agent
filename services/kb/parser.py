"""Markdown note parser: frontmatter, tags, wiki-links, heading-aware sections."""

import re

import frontmatter

from .models import ParsedNote, RawNote, Section

WIKILINK_RE = re.compile(r"\[\[([^\]\|#]+)")
# \w with re.UNICODE covers Cyrillic; a tag must not follow a word char (so "#Заголовок"
# in running text matches, but "x#y" and markdown headings "# Текст" do not).
INLINE_TAG_RE = re.compile(r"(?<![\w/&])#([\w/\-]+)", re.UNICODE)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def parse_note(raw: RawNote) -> ParsedNote:
    try:
        post = frontmatter.loads(raw.content)
        meta, body = dict(post.metadata or {}), post.content
    except Exception:
        meta, body = {}, raw.content  # malformed YAML must not break indexing

    tags = _extract_tags(meta, body)
    links = sorted({m.strip() for m in WIKILINK_RE.findall(body) if m.strip()})

    parts = raw.rel_path.split("/")
    folder = parts[0] if len(parts) > 1 else ""
    title = str(meta.get("title") or "").strip() or parts[-1].removesuffix(".md")

    return ParsedNote(
        rel_path=raw.rel_path,
        title=title,
        folder=folder,
        tags=tags,
        links=links,
        sections=_split_sections(body),
        mtime=raw.mtime,
        content_hash=raw.content_hash,
    )


def _extract_tags(meta: dict, body: str) -> list[str]:
    fm_tags = meta.get("tags") or meta.get("tag") or []
    if isinstance(fm_tags, str):
        fm_tags = [t for t in re.split(r"[,\s]+", fm_tags) if t]
    inline = INLINE_TAG_RE.findall(body)
    return sorted({str(t).lstrip("#").strip() for t in [*fm_tags, *inline] if str(t).strip()})


def _split_sections(body: str) -> list[Section]:
    """Split the body at headings, keeping a breadcrumb of the heading path.

    Headings inside fenced code blocks are ignored.
    """
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []  # (level, heading text)
    buf: list[str] = []
    in_fence = False

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            sections.append(Section(breadcrumb=" > ".join(h for _, h in stack), text=text))
        buf.clear()

    for line in body.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            buf.append(line)
            continue
        match = None if in_fence else HEADING_RE.match(line)
        if match:
            flush()
            level = len(match.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, match.group(2).strip()))
        else:
            buf.append(line)
    flush()
    return sections
