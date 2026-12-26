"""A guide page's Markdown as blocks a TV can draw, without a browser.

The TV app has no web view, so a page goes to it as a short list of plain
blocks, and the app draws them in its own type:

    {"kind": "heading", "level": 1-3, "runs": [...]}
    {"kind": "text", "runs": [...]}
    {"kind": "item", "mark": "•" | "1.", "depth": 0-3, "runs": [...]}

A run is `{"text": "..."}`, with `"bold": true` where the page has it. Links
to other pages of the guide leave the text and come back beside it, as
buttons the remote can reach. What a TV can't show is left out (pictures,
HTML) or said plainly (a link to the web is its words; a table is a line a
row). This reads the Markdown a person writes in a guide, not all of
CommonMark.
"""

from __future__ import annotations

import html
import posixpath
import re
from typing import Any
from urllib.parse import unquote, urlsplit

#: A longer page is read up to here, before any of the patterns below see it.
MAX_SOURCE = 200_000
#: And one paragraph up to here: each pattern runs over it in one go, and holds up the
#: rest of the server meanwhile, whichever thread it is on.
MAX_BLOCK_SOURCE = 10_000
MAX_BLOCKS = 300
MAX_LINKS = 60
#: The longest one block's words: a paragraph taller than the screen can't be scrolled to.
MAX_WORDS = 1200

# A page is whatever someone typed, so no pattern here may go back over the page once
# for each mark in it: what is between two marks has a longest length, or can't hold
# the mark that opens it.
_FENCE = re.compile(r"^\s*(```+|~~~+)")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s(.*)$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d{1,4}[.)])\s+(.*)$")
_RULE = re.compile(r"^\s{0,3}([-*_])\s*(?:\1\s*){2,}$")
_UNDERLINE = re.compile(r"^\s{0,3}(=+|-+)\s*$")
_TABLE_RULE = re.compile(r"^\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?$")
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_IMAGE = re.compile(r"!\[[^\[\]]*\]\((?:[^()\s]|\([^()]*\))*(?:\s+\"[^\"]*\")?\)")
_LINK = re.compile(r"\[([^\[\]]+)\]\(<?((?:[^()\s<>]|\([^()]*\))*)>?(?:\s+\"[^\"]*\")?\)")
_AUTOLINK = re.compile(r"<(https?://[^<>\s]+)>")
_CODE = re.compile(r"(?<!`)(`{1,3})(?!`)(.{1,500}?)(?<!`)\1(?!`)")
_BOLD = re.compile(r"(\*\*|__)(?=\S)(.{1,500}?)(?<=\S)\1")
_ITALIC = re.compile(
    r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])"
    r"|(?<![\w_])_(?=\S)([^_]+?)(?<=\S)_(?![\w_])"
)
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")


_PRIVATE = re.compile("[\ue000-\uf8ff]")
_NOT_PRIVATE = re.compile("[^\ue000-\uf8ff]+")


def _without_comments(text: str) -> str:
    """The page without its `<!-- notes -->`; one that never ends is left as it is."""
    kept: list[str] = []
    at = 0
    while (start := text.find("<!--", at)) >= 0 and (end := text.find("-->", start + 4)) >= 0:
        kept.append(text[at:start])
        at = end + 3
    return "".join(kept) + text[at:]


def _heading_words(text: str) -> str:
    """A heading's words without the `##` that may close it."""
    text = text.strip()
    open_end = text.rstrip("#")
    return open_end.rstrip() if not open_end or open_end[-1].isspace() else text


def without_front_matter(text: str) -> str:
    """The page without the `---` block of settings above it."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return text
    end = re.search(r"^(?:---|\.\.\.)\s*$", text[4:], re.MULTILINE)
    return text[4 + end.end():] if end else text


def target_of(href: str, page: str, known: set[str]) -> str | None:
    """The guide page `href` on `page` opens, one of `known`; None for the web,
    a file, a place on this page, or a page the link does not share.

    As Homedocs reads a link: relative to the page, `.md` optional, a folder
    meaning its index page.
    """
    parts = urlsplit(href)
    if parts.scheme or parts.netloc or not parts.path or parts.path.startswith("/"):
        return None
    path = posixpath.normpath(posixpath.join(posixpath.dirname(page), unquote(parts.path)))
    tries = (path, f"{path}.md", posixpath.join(path, "index.md"))
    return next((t for t in tries if t in known and t != page), None)


def _plain(text: str) -> str:
    """Words without the marks a TV does not draw."""
    text = _ITALIC.sub(lambda m: m.group(1) or m.group(2), text)
    text = _TAG.sub("", text)
    # Between the stand-ins `runs_of` put in, so an entity can't spell one of those.
    return _NOT_PRIVATE.sub(lambda m: _PRIVATE.sub("", html.unescape(m.group())), text)


def runs_of(text: str) -> list[dict[str, Any]]:
    """One block's words, bold told apart."""
    kept: list[str] = []

    def keep(words: str) -> str:
        # Out of the way of the marks: a private-use character stands for each.
        kept.append(words)
        return chr(0xE000 + len(kept) - 1) if len(kept) <= 6000 else words

    text = _PRIVATE.sub("", text)
    text = _CODE.sub(lambda m: keep(m.group(2).strip()), text)
    text = _ESCAPED.sub(lambda m: keep(m.group(1)), text)

    def put_back(words: str) -> str:
        return _PRIVATE.sub(lambda m: kept[ord(m.group()) - 0xE000], words)

    runs: list[dict[str, Any]] = []

    def add(words: str, bold: bool) -> None:
        words = re.sub(r"\s+", " ", put_back(_plain(words)))
        if words:
            runs.append({"text": words, "bold": True} if bold else {"text": words})

    at = 0
    for m in _BOLD.finditer(text):
        add(text[at:m.start()], False)
        add(m.group(2), True)
        at = m.end()
    add(text[at:], False)
    if runs:
        runs[0]["text"] = runs[0]["text"].lstrip()
        runs[-1]["text"] = runs[-1]["text"].rstrip()
    return [r for r in runs if r["text"]]


def _split_long(block: dict[str, Any]) -> list[dict[str, Any]]:
    """A block in pieces of at most MAX_WORDS, cut at a space."""
    if sum(len(r["text"]) for r in block["runs"]) <= MAX_WORDS:
        return [block]
    out: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    room = MAX_WORDS
    for run in block["runs"]:
        text = run["text"]
        while len(text) > room:
            cut = text.rfind(" ", 0, room)
            if cut <= 0 and runs:
                cut = 0
            elif cut <= 0:
                cut = room
            if text[:cut]:
                runs.append({**run, "text": text[:cut]})
            out.append({**block, "runs": runs})
            runs, room, text = [], MAX_WORDS, text[cut:].lstrip()
        if text:
            runs.append({**run, "text": text})
            room -= len(text)
    if runs:
        out.append({**block, "runs": runs})
    # Only the first piece of a list item has its mark.
    return [out[0], *({**b, "mark": ""} if "mark" in b else b for b in out[1:])]


def read_page(
    markdown: str, page: str, known: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """A page as (blocks, links to other pages of the guide)."""
    links: list[dict[str, str]] = []

    def link(m: re.Match[str]) -> str:
        words, target = m.group(1), target_of(m.group(2), page, known)
        if target and len(links) < MAX_LINKS and all(e["page"] != target for e in links):
            label = "".join(r["text"] for r in runs_of(words))
            if label:
                links.append({"page": target, "label": label})
        return words

    blocks: list[dict[str, Any]] = []

    def add(kind: str, text: str, **more: Any) -> None:
        text = _LINK.sub(link, _AUTOLINK.sub(r"\1", _IMAGE.sub("", text[:MAX_BLOCK_SOURCE])))
        runs = runs_of(text)
        if runs:
            blocks.extend(_split_long({"kind": kind, **more, "runs": runs}))

    paragraph: list[str] = []
    item: tuple[str, int] | None = None
    indents: list[int] = []

    def flush() -> None:
        nonlocal item
        if paragraph:
            text = " ".join(line.strip() for line in paragraph)
            if item is not None:
                add("item", text, mark=item[0], depth=item[1])
            else:
                add("text", text)
        paragraph.clear()
        item = None

    fence = ""
    lines = _without_comments(without_front_matter(markdown[:MAX_SOURCE])).split("\n")
    for number, raw in enumerate(lines):
        if len(blocks) >= MAX_BLOCKS:
            break
        line = raw.expandtabs(4)
        if found := _FENCE.match(line):
            if not fence:
                flush()
                fence = found.group(1)
                continue
            if found.group(1).startswith(fence):
                fence = ""
                continue
        if fence:
            if line.strip():
                blocks.append({"kind": "text", "runs": [{"text": line.strip()[:MAX_WORDS]}]})
            continue
        line = re.sub(r"^\s{0,3}(?:>\s?)+", "", line)  # a quote is its words
        if not line.strip():
            flush()
            continue
        if found := _HEADING.match(line):
            flush()
            indents.clear()
            add("heading", _heading_words(found.group(2)), level=min(3, len(found.group(1))))
            continue
        if paragraph and item is None and (found := _UNDERLINE.match(line)):
            text = " ".join(part.strip() for part in paragraph)
            paragraph.clear()
            add("heading", text, level=1 if "=" in found.group(1) else 2)
            continue
        if _RULE.match(line):
            flush()
            continue
        if "|" in line and (
            _TABLE_RULE.match(line.strip())
            or line.lstrip().startswith("|")
            or (number + 1 < len(lines) and "|" in lines[number + 1]
                and _TABLE_RULE.match(lines[number + 1].strip()))
        ):
            flush()
            if not _TABLE_RULE.match(line.strip()):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                add("text", " · ".join(c for c in cells if c))
            continue
        if found := _ITEM.match(line):
            flush()
            indent, mark = len(found.group(1)), found.group(2)
            while indents and indent <= indents[-1]:
                indents.pop()
            depth = min(3, len(indents))
            indents.append(indent)
            item = ("•" if mark in "-*+" else f"{mark[:-1]}.", depth)
            text = re.sub(r"^\[([ xX])\]\s+", lambda m: "☐ " if m.group(1) == " " else "☑ ",
                          found.group(3))
            paragraph.append(text)
            continue
        if not line.startswith(" ") and not paragraph:
            indents.clear()
        paragraph.append(line)
    flush()
    return blocks[:MAX_BLOCKS], links
