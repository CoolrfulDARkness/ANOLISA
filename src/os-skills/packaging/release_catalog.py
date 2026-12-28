#!/usr/bin/env python3
"""Select the Skill directories and adapter entries used by default delivery."""

import argparse
from pathlib import Path
import re
import shutil
from typing import List


CATALOG = Path("packaging/released-skills.txt")
SKILL_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*")
TABLE = re.compile(r"(?m)^[ \t]*\[")
ADAPTER_SKILL = re.compile(r"\[\[adapters\.(openclaw|hermes)\.skills\]\][ \t]*(?:#.*)?")
NAME = re.compile(
    r"""(?m)^[ \t]*name[ \t]*=[ \t]*["']([A-Za-z0-9][A-Za-z0-9_.-]*)["'][ \t]*(?:#.*)?$"""
)
SOURCE = re.compile(
    r"""(?m)^[ \t]*source[ \t]*=[ \t]*["']\{datadir\}/skills/([A-Za-z0-9][A-Za-z0-9_.-]*)/["'][ \t]*(?:#.*)?$"""
)
TOP_KEY = re.compile(
    r"""(?m)^[ \t]*((?:(?:"(?:[^"\\]|\\.)*"|'[^']*'|[A-Za-z0-9_-]+)[ \t]*\.[ \t]*)*(?:"(?:[^"\\]|\\.)*"|'[^']*'|[A-Za-z0-9_-]+))[ \t]*="""
)
ADAPTER_TABLE = re.compile(r"\[\[adapters\]\][ \t]*(?:#.*)?")
ADAPTER_VALUE = re.compile(
    r'(?P<key>framework|name|display_name|adapter_type|trust|dest)[ \t]*=[ \t]*"(?P<value>[^"\\\r\n]+)"'
    r"[ \t]*(?:#.*)?"
)
ADAPTER_DETECT = re.compile(
    r'detect[ \t]*=[ \t]*\{[ \t]*binary[ \t]*=[ \t]*"[\w.-]+"[ \t]*\}[ \t]*(?:#.*)?'
)
_TABLE_COMMENT = re.compile(r"""(?:"(?:[^"\\]|\\.)*"|'[^']*')|(#.*)""")
_TABLE_PART = re.compile(r"""\s*(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([A-Za-z0-9_-]+))\s*""")


def _unescape_basic(value: str) -> str:
    escapes = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}
    def replace(match):
        escape = match.group(1)
        if escape in escapes:
            return escapes[escape]
        if escape[0] in "uU":
            return chr(int(escape[1:], 16))
        raise ValueError("unsupported TOML escape: \\" + escape)
    return re.sub(r'\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|.)', replace, value)


def _parse_key_path(body: str) -> tuple:
    parts = []
    pos = 0
    while pos < len(body):
        match = _TABLE_PART.match(body, pos)
        if not match:
            return ()
        for group in (1, 2, 3):
            if match.group(group) is not None:
                parts.append(_unescape_basic(match.group(group)) if group == 1 else match.group(group))
                break
        pos = match.end()
        if pos < len(body):
            if body[pos] != ".":
                return ()
            pos += 1
    return tuple(parts)


def _table_path(header: str) -> tuple:
    """Parse a TOML table header into its key path."""
    stripped = _TABLE_COMMENT.sub(lambda match: "" if match.group(1) else match.group(0), header).strip()
    if stripped.startswith("[[") and stripped.endswith("]]"):
        return _parse_key_path(stripped[2:-2])
    if stripped.startswith("[") and stripped.endswith("]"):
        return _parse_key_path(stripped[1:-1])
    return ()


def _skip_line(text: str, index: int) -> int:
    newline = text.find("\n", index)
    return len(text) if newline == -1 else newline


def _mask_range(chars: list, start: int, end: int) -> None:
    for pos in range(start, min(end, len(chars))):
        if chars[pos] not in "\r\n":
            chars[pos] = " "


def _skip_string(text: str, index: int) -> int:
    if text.startswith('"""', index) or text.startswith("'''", index):
        delimiter = text[index : index + 3]
        index += 3
        while index < len(text):
            if delimiter == '"""' and text[index] == "\\":
                index += 2
                continue
            if text.startswith(delimiter, index):
                return index + 3
            index += 1
        return index
    quote = text[index]
    index += 1
    while index < len(text):
        if quote == '"' and text[index] == "\\":
            index += 2
            continue
        if text[index] == quote:
            return index + 1
        if text[index] == "\n":
            return index
        index += 1
    return index


def _mask_multiline_strings(text: str) -> str:
    """Replace multiline string and array bodies with spaces so header regexes ignore them."""
    chars = list(text)
    index = 0
    length = len(text)
    line_start = True
    while index < length:
        char = text[index]
        if char == "\n":
            line_start = True
            index += 1
            continue
        if line_start and char in " \t\r":
            index += 1
            continue
        if line_start and char in "#[":
            index = _skip_line(text, index)
            continue
        line_start = False
        if char == "#":
            index = _skip_line(text, index)
            continue
        if char in "\"'":
            end = _skip_string(text, index)
            if text.startswith('"""', index) or text.startswith("'''", index):
                _mask_range(chars, index, end)
            index = end
            continue
        if char == "[":
            start, depth = index, 1
            index += 1
            while index < length and depth:
                current = text[index]
                if current == "#":
                    index = _skip_line(text, index)
                elif current in "\"'":
                    index = _skip_string(text, index)
                else:
                    depth += (current == "[") - (current == "]")
                    index += 1
            _mask_range(chars, start, index)
            continue
        index += 1
    return "".join(chars)


def _has_top_level_adapter_key(text: str) -> bool:
    for match in TOP_KEY.finditer(text):
        path = _parse_key_path(match.group(1).strip())
        if path and path[0] in ("skills", "adapters"):
            return True
    return False


def read_catalog(source: Path) -> List[Path]:
    """Read the release list and verify every entry names a real Skill."""
    result = []
    names = set()
    for line in (source / CATALOG).read_text(encoding="utf-8").splitlines():
        item = line.split("#", 1)[0].strip()
        if not item:
            continue
        if not SKILL_PATH.fullmatch(item):
            raise ValueError(f"invalid released Skill directory: {item}")
        path = Path(item)
        folder = source / path
        manifest = folder / "SKILL.md"
        if (
            (source / path.parent).is_symlink()
            or folder.is_symlink()
            or not manifest.is_file()
            or manifest.is_symlink()
        ):
            raise ValueError(f"released Skill has no regular SKILL.md: {path}")
        if path.name in names:
            raise ValueError(f"duplicate released Skill name: {path.name}")
        result.append(path)
        names.add(path.name)
    if not result:
        raise ValueError("the OS Skills release list is empty")
    return result


def release_manifest(text: str, released: List[Path]) -> str:
    """Filter the manifest's two adapter arrays while preserving unrelated TOML."""
    names = {path.name for path in released}
    masked = _mask_multiline_strings(text)
    starts = [match.start() for match in TABLE.finditer(masked)]
    output = [text[: starts[0]]] if starts else [text]
    if _has_top_level_adapter_key(masked[: starts[0] if starts else len(masked)]):
        raise ValueError("unsupported top-level OS Skills adapter declaration")
    seen = set()
    framework = None
    for start, end in zip(starts, starts[1:] + [len(text)]):
        section = text[start:end]
        header, _, contents = section.lstrip().partition("\n")
        lines = [
            line.strip()
            for line in contents.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        skill_table = ADAPTER_SKILL.fullmatch(header)
        if ADAPTER_TABLE.fullmatch(header):
            values = {}
            for line in lines:
                field = ADAPTER_VALUE.fullmatch(line)
                if field:
                    if field["key"] in values:
                        raise ValueError(
                            f"duplicate OS Skills adapter field: {field['key']}"
                        )
                    values[field["key"]] = field["value"]
                elif not ADAPTER_DETECT.fullmatch(line):
                    raise ValueError("unsupported field in OS Skills adapter table")
            framework = values.get("framework")
            if framework not in {"openclaw", "hermes"}:
                raise ValueError(
                    f"unsupported OS Skills adapter framework: {framework}"
                )
        elif skill_table:
            entry_names = NAME.findall(contents)
            sources = SOURCE.findall(contents)
            if (
                skill_table[1] != framework
                or len(lines) != 2
                or len(entry_names) != 1
                or sources != entry_names
            ):
                raise ValueError(f"invalid OS Skills adapter entry in {header}")
            key = (skill_table[1], entry_names[0])
            if key in seen:
                raise ValueError(
                    f"duplicate OS Skills adapter entry in {header}: {entry_names[0]}"
                )
            seen.add(key)
            if entry_names[0] not in names:
                continue
        elif _table_path(header)[:1] == ("adapters",):
            raise ValueError(f"unsupported OS Skills adapter declaration in {header}")
        output.append(section)
    return "".join(output)


def stage(source: Path, destination: Path, released: List[Path], layout: str) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink() or any(destination.iterdir()):
        raise ValueError(f"OS Skills staging destination must be empty: {destination}")
    for path in released:
        target = destination / (path if layout == "source" else path.name)
        shutil.copytree(source / path, target)


def check_payload(source: Path, released: List[Path]) -> None:
    """Do not let a released directory pull in unlisted Skill roots or links."""
    for path in released:
        folder = source / path
        for child in folder.rglob("*"):
            if child.is_symlink():
                raise ValueError(
                    f"released Skill payload contains a symlink: {child.relative_to(source)}"
                )
            if child.name == "SKILL.md" and child.parent != folder:
                raise ValueError(
                    f"released Skill payload contains another Skill: {child.relative_to(source)}"
                )
            if not (child.is_file() or child.is_dir()):
                raise ValueError(
                    f"released Skill payload is not a regular file or directory: {child.relative_to(source)}"
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.required = True  # Python 3.6 does not accept required as a keyword.
    commands.add_parser("paths").add_argument("source", type=Path)
    manifest = commands.add_parser("manifest")
    manifest.add_argument("source", type=Path)
    manifest.add_argument("output", type=Path)
    staging = commands.add_parser("stage")
    staging.add_argument("source", type=Path)
    staging.add_argument("destination", type=Path)
    staging.add_argument("--layout", required=True, choices=("source", "flat"))
    args = parser.parse_args()
    try:
        released = read_catalog(args.source)
        if args.action == "paths":
            check_payload(args.source, released)
            for path in released:
                print(f"./{path.as_posix()}/SKILL.md")
        elif args.action == "manifest":
            text = (args.source / "component.toml").read_text(encoding="utf-8")
            args.output.write_text(release_manifest(text, released), encoding="utf-8")
        else:
            check_payload(args.source, released)
            stage(args.source, args.destination, released, args.layout)
    except (OSError, ValueError) as error:
        parser.exit(1, f"os-skills release catalog: {error}\n")


if __name__ == "__main__":
    main()
