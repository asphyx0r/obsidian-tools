#!/usr/bin/env python3
"""Update the table of contents of one opted-in Obsidian note."""

from __future__ import annotations

import argparse
import difflib
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Final

SCRIPT_NAME: Final = Path(__file__).name
SCRIPT_VERSION: Final = "0.1.0"
BINARY: Final = "bitdowntoc_windows.exe"
START: Final = (
    "<!-- TOC start (generated with https://github.com/derlin/bitdowntoc) -->"
)
END: Final = "<!-- TOC end -->"
PLACEHOLDER: Final = "[TOC]"
USAGE: Final = (
    f"{SCRIPT_NAME} [-h|--help] [--version] [--dry-run] [-v|--verbose]\n"
    f"       {' ' * len(SCRIPT_NAME)} [--bitdowntoc-path PATH] NOTE"
)


class TocError(Exception):
    """The note cannot be updated safely."""


class UsageError(Exception):
    """Invalid command-line arguments."""


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise UsageError(message)


def arguments(argv: list[str]) -> argparse.Namespace | None:
    version = f"{SCRIPT_NAME} v{SCRIPT_VERSION}"
    options = argv[: argv.index("--")] if "--" in argv else argv
    if "-h" in options or "--help" in options:
        print(f"""{version}

usage: {USAGE}

Update the H2 and H3 table of contents in one Obsidian note with toc: true.

options:
  -h, --help              show this help message and exit
  --version               show version and exit
  --dry-run               show the execution plan without side effects
  -v, --verbose           enable DEBUG console logging
  --bitdowntoc-path PATH  use this executable instead of searching PATH

arguments:
  NOTE                    existing UTF-8 Markdown note""")
        return None
    if "--version" in options:
        print(version)
        return None
    parser = Parser(prog=SCRIPT_NAME, add_help=False, allow_abbrev=False)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--bitdowntoc-path", action="append", metavar="PATH")
    parser.add_argument("note", metavar="NOTE", type=Path)
    args = parser.parse_args(argv)
    if args.bitdowntoc_path is not None:
        if len(args.bitdowntoc_path) != 1 or not args.bitdowntoc_path[0].strip():
            raise UsageError("expected one non-empty --bitdowntoc-path")
        args.bitdowntoc_path = args.bitdowntoc_path[0]
    return args


def executable(explicit: str | None) -> Path:
    if explicit is None:
        # Windows executable lookup can implicitly search the working directory.
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            if directory:
                path = Path(directory.strip('"')) / BINARY
                if path.is_file():
                    break
        else:
            raise TocError(f"{BINARY} not found. Use --bitdowntoc-path PATH.")
    else:
        path = Path(explicit)
    if not path.is_file() or not os.access(path, os.R_OK):
        raise TocError(f"BitDownToc executable missing or unreadable: {path}")
    with path.open("rb"):
        pass
    return path.absolute()


def read_note(path: Path) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise TocError(f"Expected an existing regular note: {path}")
    if (
        not os.access(path, os.R_OK | os.W_OK)
        or not path.stat().st_mode & stat.S_IWRITE
    ):
        raise TocError(f"Note must be readable and writable: {path}")
    # Opening an existing file without truncation checks the effective permissions.
    with path.open("r+b") as stream:
        return stream.read()


def yaml_enabled(header: str) -> bool:
    try:
        import yaml
    except ImportError as exc:
        raise TocError(
            "PyYAML is required. Install it in this Python environment."
        ) from exc

    class HeaderLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            mapping = super().construct_mapping(node, deep=deep)
            if len(mapping) != len(node.value):
                raise TocError("Duplicate key in YAML front matter.")
            return mapping

    # Limit implicit booleans to YAML 1.2 spellings without changing SafeLoader.
    bool_tag = "tag:yaml.org,2002:bool"
    HeaderLoader.yaml_implicit_resolvers = {
        key: [(tag, pattern) for tag, pattern in rules if tag != bool_tag]
        for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    HeaderLoader.add_implicit_resolver(
        bool_tag, re.compile(r"^(true|True|TRUE|false|False|FALSE)$"), list("tTfF")
    )
    try:
        data = yaml.load(header, Loader=HeaderLoader)
    except (yaml.YAMLError, ValueError, KeyError, OverflowError, RecursionError) as exc:
        raise TocError("Invalid YAML front matter. Check the note properties.") from exc
    if data is None:
        return False
    if not isinstance(data, dict):
        raise TocError("Expected a mapping in the YAML front matter.")
    return data.get("toc") is True


def enabled_body(text: str) -> str | None:
    opening = re.match(r"---[ \t]*\r?\n", text)
    if not opening:
        return None
    closing = re.compile(r"^---[ \t]*(?:\r?\n|\Z)", re.M).search(text, opening.end())
    if not closing:
        raise TocError("Missing YAML front matter closing delimiter.")
    if not yaml_enabled(text[opening.end() : closing.start()]):
        return None
    return text[closing.end() :]


@dataclass(frozen=True)
class Heading:
    level: int
    title: str
    target: str
    parent: str
    line: int


@dataclass(frozen=True)
class Block:
    start: int
    end: int
    newline: str


def visible_title(raw: str) -> str:
    """Extract display text without interpreting inline code as markup."""
    parts = re.split(r"(`+[^`\n]+`+)", raw)
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = part.strip("`")
            continue
        part = re.sub(r"!?\[\[([^\[\]]+)\]\]", lambda m: m[1].split("|")[-1], part)
        part = re.sub(r"!?\[([^\]]+)\]\((?:[^()]|\([^()]*\))*\)", r"\1", part)
        part = re.sub(r"!?\[([^\]]+)\]\[[^\]]*\]", r"\1", part)
        part = re.sub(
            r"(?<!\w)(\*{1,3}|_{1,3}|~~|==)(\S(?:.*?\S)?)\1(?!\w)", r"\2", part
        )
        parts[i] = re.sub(r"\\([\\*_~`])", r"\1", part)
    return "".join(parts).strip()


def scan(body: str) -> tuple[Block | None, list[Heading]]:
    """Locate a single replaceable span, retaining the original line offsets."""
    block = None
    start = None
    headings = []
    parent = ""
    fence = ""
    fence_indent = 0
    comment_end = ""
    offset = 0

    for line in body.splitlines(keepends=True):
        pos = offset
        offset += len(line)
        raw = line.rstrip("\r\n")
        stripped = raw.strip()
        if comment_end:
            if comment_end in raw:
                comment_end = ""
            continue
        # Measure indentation at four-column tab stops, preserving raw offsets.
        expanded = raw.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip(" "))
        if fence:
            if (
                indent <= fence_indent + 3
                and stripped.startswith(fence)
                and not stripped.strip(fence[0])
            ):
                fence = ""
            continue
        if indent >= 4:
            continue
        # A code fence can begin in a list. A backtick in its info string
        # instead indicates inline code, e.g. ```example```.
        opening = re.match(
            r" {0,3}((?:[-+*]|\d{1,9}[.)]) +)?(`{3,}|~{3,})(.*)", expanded
        )
        if opening and (opening[2][0] == "~" or "`" not in opening[3]):
            fence = opening[2]
            fence_indent = opening.start(2) if opening[1] else 0
            continue
        if stripped in (START, "<!-- TOC start -->", PLACEHOLDER):
            if block is not None or start is not None:
                raise TocError("Multiple TOC locations. Keep only one marker or block.")
            newline = "\r\n" if line.endswith("\r\n") else "\n"
            if stripped == PLACEHOLDER:
                block = Block(pos, pos + len(raw), newline)
            else:
                start = pos
            continue
        if stripped == END:
            if start is None:
                raise TocError("TOC end without a matching start.")
            block = Block(start, pos + len(raw), newline)
            start = None
            continue
        if re.match(r"<!--\s*TOC\s+(start|end)\b", stripped, re.I):
            raise TocError("Unrecognized TOC delimiter. Check the existing block.")
        outside_code = re.sub(r"`[^`]*`", "", raw)
        if outside_code.rfind("<!--") > outside_code.rfind("-->"):
            comment_end = "-->"
        elif outside_code.count("%%") % 2:
            comment_end = "%%"
        if start is not None:
            continue
        match = re.fullmatch(r" {0,3}(#{1,6})[ \t]+(.+)", raw)
        if match:
            level = len(match[1])
            source = re.sub(r"[ \t]+#+[ \t]*$", "", match[2]).strip()
            title = visible_title(source)
            # Obsidian also looks up link destinations and aliases in a heading.
            target = title
            if "[" in source:
                target = visible_title(re.sub(r"[\[\]()|]+", " ", source))
            target = " ".join(re.sub(r"[\[\]#|^]", " ", target).split())
            if level <= 2:
                parent = target if level == 2 else ""
            headings.append(Heading(level, title, target, parent, pos))
    if start is not None:
        raise TocError("Incomplete TOC block. Missing TOC end.")
    return block, headings


def heading_key(title: str) -> str:
    return re.sub(r"[\W_]+", " ", title.casefold()).strip()


def native_links(selected: list[Heading], headings: list[Heading]) -> list[str]:
    counts = Counter(heading_key(h.target) for h in headings)
    paths = Counter((heading_key(h.parent), heading_key(h.target)) for h in headings)
    links = []
    for h in selected:
        key = heading_key(h.target)
        parent = heading_key(h.parent)
        if (
            not key
            or not h.title
            or re.search(r"[\[\]|]|%%|<!--|-->", h.title + h.target)
        ):
            raise TocError(f"Cannot safely link heading: {h.title!r}")
        if counts[key] == 1:
            alias = "" if h.target == h.title else f"|{h.title}"
            links.append(f"[[#{h.target}{alias}]]")
        elif (
            h.level == 3
            and parent
            and counts[parent] == 1
            and paths[parent, key] == 1
            and not re.search(r"[\[\]#|^]|%%", h.parent)
        ):
            links.append(f"[[#{h.parent}#{h.target}|{h.title}]]")
        else:
            raise TocError(f"Ambiguous heading: {h.title!r}. Rename the duplicate.")
    return links


def generate(binary: Path, selected: list[Heading]) -> list[str]:
    """Pass only eligible headings to BitDownToc and check its response."""
    source = [PLACEHOLDER, ""]
    source.extend(f"{'#' * h.level} {h.title}" for h in selected)
    result = subprocess.run(
        [
            str(binary),
            "-p",
            "github",
            "--toc-only",
            "--max-level",
            "3",
            "--indent-chars=-",
            "--indent-spaces",
            "2",
            "-",
        ],
        input="\n".join(source) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if result.returncode:
        raise TocError(f"BitDownToc failed with exit code {result.returncode}.")
    lines = result.stdout.strip().splitlines()
    if len(lines) < 2 or lines[0] != START or lines[-1] != END:
        raise TocError("Invalid BitDownToc output. Check the binary and version.")
    items = [line for line in lines[1:-1] if line.strip()]
    if len(items) != len(selected):
        raise TocError("BitDownToc output does not match the note headings.")
    first_level = min((h.level for h in selected), default=2)
    bullets = []
    for item, h in zip(items, selected, strict=True):
        match = re.fullmatch(r"( *- )\[(.*)\]\(#[^()]*\)", item)
        if (
            not match
            or match[2] != h.title
            or match[1] != "  " * (h.level - first_level) + "- "
        ):
            raise TocError("Unexpected BitDownToc title, order or indentation.")
        # BitDownToc promotes a list of H3s to the top level.
        bullets.append("  " * (first_level - 2) + match[1])
    return bullets


def is_elevated() -> bool:
    if os.name == "nt":
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


def replace_note(path: Path, original: bytes, updated: bytes) -> None:
    if is_elevated():
        print("WARNING: Elevated privileges. Update this note? [Y/N]", file=sys.stderr)
        if not sys.stdin.isatty() or sys.stdin.readline().rstrip("\r\n") != "Y":
            raise TocError("Elevated write refused. Confirm with Y in a terminal.")
    if not os.access(path.parent, os.W_OK):
        raise TocError("Cannot create the replacement in the note directory.")
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(updated)
        temporary.chmod(stat.S_IMODE(path.stat().st_mode))
        if read_note(path) != original:
            raise TocError("Note changed during generation. Retry with the new note.")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    if path.read_bytes() != updated:
        raise TocError("Unable to verify the updated note. Check its contents.")


def update(args: argparse.Namespace) -> None:
    path = args.note
    binary = executable(args.bitdowntoc_path)
    original = read_note(path)
    text = original.decode("utf-8-sig")
    body = enabled_body(text)
    if body is None:
        print("Skipped: toc is not enabled.")
        return

    block, headings = scan(body)
    selected = [
        h
        for h in headings
        if h.level in (2, 3) and (block is None or h.line >= block.end)
    ]
    if args.verbose:
        print(f"DEBUG: Generating a TOC for {len(selected)} headings.", file=sys.stderr)
    bullets = generate(binary, selected)
    if block is None:
        print("WARNING: No [TOC] marker or TOC block found.", file=sys.stderr)
        print("No change.")
        return
    if not selected:
        print("WARNING: No H2 or H3 headings. Keeping [TOC].", file=sys.stderr)
        toc = PLACEHOLDER
    else:
        links = native_links(selected, headings)
        entries = [b + link for b, link in zip(bullets, links, strict=True)]
        toc = "\n".join([START, "", *entries, "", END])

    old = body[block.start : block.end]
    replacement = toc.replace("\n", block.newline)
    if old == replacement:
        print("No change.")
        return
    if args.dry_run:
        print("Would update the TOC. Actual write access is not guaranteed.")
        for line in difflib.unified_diff(
            old.splitlines(),
            replacement.splitlines(),
            fromfile="Current TOC",
            tofile="Proposed TOC",
            lineterm="",
        ):
            print(line)
        return
    # Slice the original bytes so the BOM, properties and outside line endings survive.
    start = len(original) - len(body[block.start :].encode("utf-8"))
    end = start + len(old.encode("utf-8"))
    updated = original[:start] + replacement.encode("utf-8") + original[end:]
    replace_note(path, original, updated)
    print("Updated the TOC.")


def main(argv: list[str] | None = None) -> int:
    try:
        args = arguments(sys.argv[1:] if argv is None else argv)
        if args is None:
            return 0
        if args.verbose:
            print(
                "DEBUG: Checking the executable and note permissions.", file=sys.stderr
            )
        update(args)
        return 0
    except UsageError as exc:
        print(f"Error: {exc}. Use -h for help.", file=sys.stderr)
        return 2
    except TocError as exc:
        print(f"Error: {exc}", file=sys.stderr)
    except UnicodeError:
        print(
            "Error: Expected UTF-8 data from the note and BitDownToc.", file=sys.stderr
        )
    except subprocess.TimeoutExpired:
        print("Error: BitDownToc timed out.", file=sys.stderr)
    except OSError as exc:
        print(f"Error: File or executable access failed: {exc}", file=sys.stderr)
    except Exception:
        print("Error: Unexpected internal failure.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
