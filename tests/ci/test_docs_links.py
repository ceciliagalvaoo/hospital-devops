"""Every relative link and image of the Markdown files points to a file or folder that exists
(DOC-02, #390), so that moving a document cannot break a link unnoticed. Links to other sites,
e-mail addresses and anchors within the same page are not checked; a link with an anchor is
checked for its file."""

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]

# [text](target) and ![alt](target), with an optional "title" or 'title'; <img src="target">.
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
HTML_SOURCE = re.compile(r"<img[^>]+src=\"([^\"]+)\"")
FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
INLINE_CODE = re.compile(r"`[^`\n]*`")
EXTERNAL = ("http://", "https://", "mailto:", "#")


def markdown_files() -> list[Path]:
    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.md"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return sorted(ROOT / name for name in tracked if (ROOT / name).exists())


def relative_links(text: str) -> list[str]:
    """The relative targets of the links of a Markdown text, outside code blocks and spans."""
    prose = INLINE_CODE.sub("", FENCE.sub("", text))
    targets = MARKDOWN_LINK.findall(prose) + HTML_SOURCE.findall(prose)
    return [target for target in targets if not target.startswith(EXTERNAL)]


def broken_links(path: Path) -> list[str]:
    broken = []
    for target in relative_links(path.read_text(encoding="utf-8")):
        file_part = unquote(target.split("#", 1)[0].split("?", 1)[0])
        if not (path.parent / file_part).exists():
            broken.append(target)
    return broken


def test_the_link_check_finds_the_markdown_files():
    names = {path.relative_to(ROOT).as_posix() for path in markdown_files()}

    assert {"README.md", "docs/README.md", "docs/architecture.md"} <= names


def test_the_link_parser_skips_code_and_other_sites():
    text = (
        "[a](docs/a.md) ![b](img/b.png 'x') [c](https://example.org) [d](#top) "
        '<img src="c.png"> `[e](not-a-link.md)`\n```\n[f](neither.md)\n```\n[g](e.md#part)'
    )

    assert relative_links(text) == ["docs/a.md", "img/b.png", "e.md#part", "c.png"]


@pytest.mark.parametrize(
    "path", markdown_files(), ids=lambda path: path.relative_to(ROOT).as_posix()
)
def test_every_relative_link_points_to_an_existing_file(path):
    assert broken_links(path) == []
