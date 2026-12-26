"""A guide page's Markdown as the blocks a TV draws (house_guide/pages.py)."""

from __future__ import annotations

import pytest

from homeframe.house_guide.config import GuideLinkError, split_link
from homeframe.house_guide.pages import (
    MAX_BLOCKS,
    MAX_SOURCE,
    MAX_WORDS,
    read_page,
    runs_of,
)
from homeframe.house_guide.service import pages_in

KNOWN = {"guide/index.md", "guide/lights.md", "guide/rooms/index.md", "guide/rooms/hall.md"}


def read(markdown: str, page: str = "guide/index.md"):
    return read_page(markdown, page, KNOWN)


def words(block: dict) -> str:
    return "".join(r["text"] for r in block["runs"])


def test_the_settings_block_above_a_page_is_not_shown() -> None:
    blocks, _ = read("---\ntitle: Lights\norder: 2\n---\n\nHello.\n")
    assert blocks == [{"kind": "text", "runs": [{"text": "Hello."}]}]


def test_headings_paragraphs_and_bold() -> None:
    blocks, _ = read("# One\n\nTurn the **main\nvalve** off, *slowly*.\n\n"
                     "##### Deep ##\n\nUnder\n-----\n")
    assert blocks == [
        {"kind": "heading", "level": 1, "runs": [{"text": "One"}]},
        {"kind": "text", "runs": [{"text": "Turn the "}, {"text": "main valve", "bold": True},
                                  {"text": " off, slowly."}]},
        {"kind": "heading", "level": 3, "runs": [{"text": "Deep"}]},
        {"kind": "heading", "level": 2, "runs": [{"text": "Under"}]},
    ]


def test_lists_keep_their_marks_and_depth() -> None:
    blocks, _ = read(
        "1. First\n   goes on\n2. Second\n   - under it\n     - deeper\n"
        "- [x] done\n- [ ] not\n")
    assert [(b["mark"], b["depth"], words(b)) for b in blocks] == [
        ("1.", 0, "First goes on"), ("2.", 0, "Second"), ("•", 1, "under it"),
        ("•", 2, "deeper"), ("•", 0, "☑ done"), ("•", 0, "☐ not")]


def test_links_to_the_guide_s_pages_become_buttons_and_the_web_s_only_words() -> None:
    blocks, links = read(
        "See [the lights](lights), [again](./lights.md#on), [rooms](rooms), "
        "[a site](https://example.com), [a file](manual.pdf) and [out](../secret).")
    assert words(blocks[0]) == "See the lights, again, rooms, a site, a file and out."
    assert links == [{"page": "guide/lights.md", "label": "the lights"},
                     {"page": "guide/rooms/index.md", "label": "rooms"}]
    _, links = read("[Lights](../lights) [here](hall) [home](../)", "guide/rooms/hall.md")
    assert [e["page"] for e in links] == ["guide/lights.md", "guide/index.md"]


def test_what_a_tv_can_not_show_is_left_out_or_said_plainly() -> None:
    blocks, _ = read(
        "![A photo](valve.jpg)\n\n<!-- a note\nto self -->\n\nPress <kbd>OK</kbd> &amp; wait.\n\n"
        "| Room | Light |\n|---|---|\n| Hall | One |\n\n---\n\n> A quote\n\n"
        "```yaml\n**raw**: 1\n```\n")
    assert [words(b) for b in blocks] == [
        "Press OK & wait.", "Room · Light", "Hall · One", "A quote", "**raw**: 1"]


def test_marks_in_code_and_escaped_marks_stay() -> None:
    assert runs_of(r"Type `**` or \*this\* in snake_case_name") == [
        {"text": "Type ** or *this* in snake_case_name"}]


@pytest.mark.adversarial
def test_a_huge_page_is_cut_and_a_long_paragraph_split() -> None:
    blocks, _ = read("word\n\n" * (MAX_BLOCKS + 50))
    assert len(blocks) == MAX_BLOCKS
    blocks, _ = read("- " + "word " * 1000 + "x" * (MAX_WORDS * 2))
    assert all(len(words(b)) <= MAX_WORDS for b in blocks)
    assert [b["mark"] for b in blocks][:2] == ["•", ""]


@pytest.mark.adversarial
@pytest.mark.parametrize("nasty", [
    "[" * 3000, "**" * 3000, "`" * 3001, "![" * 2000, "<a" * 3000, "_a" * 3000,
    "|-" * 3000, "[a](" * 1500, "* " * 3000, "<!--" * 1500, "- - " * 1000,
    # Each of these once took time by the square of its length.
    "**a " * 20000, "__a " * 20000, "![" * 40000, "<!--" * 40000, "`a ``b " * 20000,
    "`" * 100000, "# a" + " " * 100000 + "b", "# a" + "#" * 100000 + "b",
    " " * 100000 + "x|"])
def test_a_page_of_marks_is_read_quickly(nasty: str) -> None:
    import time

    began = time.monotonic()
    read(nasty)
    assert time.monotonic() - began < 2


@pytest.mark.adversarial
def test_a_page_past_the_cap_is_not_read() -> None:
    blocks, _ = read("x" * 50 + "\n\n<!--" + "y" * MAX_SOURCE + "-->\n\nafter")
    assert words(blocks[0]) == "x" * 50
    assert "after" not in str(blocks)


@pytest.mark.adversarial
def test_an_entity_can_not_spell_a_stand_in() -> None:
    assert runs_of("a &#xE000; b") == [{"text": "a b"}]
    assert runs_of("`one` &#xE000;&#57345; **&#xE005;two**") == [
        {"text": "one "}, {"text": "two", "bold": True}]


def test_a_heading_loses_only_the_marks_that_close_it() -> None:
    assert [words(b) for b in read("# About C#\n\n## Shut ##\n\n### ###\n")[0]] == [
        "About C#", "Shut"]


def test_a_share_link_is_its_address_and_token() -> None:
    assert split_link(" http://homedocs.example:8098/s/abc_1.de-f ") == (
        "http://homedocs.example:8098", "abc_1.de-f")
    assert split_link("homedocs.example:8098/#/s/abc.def") == (
        "http://homedocs.example:8098", "abc.def")
    assert split_link("https://docs.example.com/home/s/abc.def?x=1#y") == (
        "https://docs.example.com/home", "abc.def")
    assert split_link("https://docs.example.com/home/#/s/abc.def/page") == (
        "https://docs.example.com/home", "abc.def")


@pytest.mark.adversarial
@pytest.mark.parametrize("bad", [
    "", "homedocs.example:8098", "http://homedocs.example:8098/#/lights", "ftp://a.example/s/a.b",
    "http://a.example/s/nodot", "http://user:pw@a.example/s/a.b", "http:///s/a.b",
    "http://a.example/x?y=/s/a.b", "http://a.example/x?y=1#/s/a.b", "http://a.example/x#y/s/a.b",
    "http://a.example:port/s/a.b", "http://[a.example/s/a.b"])
def test_what_is_not_a_share_link_is_refused(bad: str) -> None:
    with pytest.raises(GuideLinkError):
        split_link(bad)


def test_the_pages_of_one_shared_page_and_of_a_folder_without_a_first_page() -> None:
    assert pages_in({"type": "page", "title": "Lights", "folder": None, "home": "lights.md"}) == [
        {"id": "lights.md", "title": "Lights", "depth": 0}]
    folder = {"type": "folder", "title": "G", "path": "g", "children": [
        {"type": "folder", "title": "Sub", "path": "g/s", "children": [
            {"type": "file", "title": "In", "path": "g/s/in.md"}]},
        {"type": "file", "title": "", "path": "g/x.md"}, "junk"]}
    assert pages_in({"type": "folder", "title": "G", "folder": folder, "home": None}) == [
        {"id": "g/s/in.md", "title": "In", "depth": 0},
        {"id": "g/x.md", "title": "g/x.md", "depth": 0}]
