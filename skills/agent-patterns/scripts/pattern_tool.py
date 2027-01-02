#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import unicodedata
import sys
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from textwrap import dedent
from typing import Any


META_SKILL_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = META_SKILL_ROOT.parent
MANIFEST_NAME = "pattern-manifest.json"
REQUIRED_MANIFEST_FIELDS = {
    "id",
    "skill",
    "title",
    "summary",
    "category",
    "tags",
    "maturity",
    "risk_level",
    "capabilities",
    "requires_human_gate",
    "source",
    "maintained_as",
}
FORBIDDEN_MANIFEST_FIELDS = {
    "problem",
    "compatibility",
    "inputs",
    "outputs",
    "workflow",
    "tools",
    "human_gates",
    "failure_modes",
    "evals",
    "exports",
    "provenance",
}
VALID_MATURITY = {"draft", "community", "runnable", "verified", "deprecated"}
VALID_RISK_LEVEL = {"low", "medium", "high", "critical"}
REQUIRED_SKILL_SECTIONS = ("## Workflow", "## Failure Modes", "## Done When")


class PatternToolError(ValueError):
    pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pattern_tool.py")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("list", help="List skill-first pattern manifests")

    search_parser = subparsers.add_parser("search", help="Search skill-first pattern manifests")
    search_parser.add_argument("query")

    subparsers.add_parser("validate", help="Validate manifests and their source skills")

    show_parser = subparsers.add_parser("show", help="Show a pattern manifest and source skill path")
    show_parser.add_argument("pattern_id")

    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            return list_patterns()
        if args.command == "search":
            return search_patterns(args.query)
        if args.command == "validate":
            return validate_patterns()
        if args.command == "show":
            return show_pattern(args.pattern_id)
    except PatternToolError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


def manifest_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for name, value in pairs:
        validate_unicode_scalars(name)
        if name in fields:
            raise PatternToolError(f"duplicate manifest field: {name}")
        fields[name] = value
    return fields


def validate_unicode_scalars(value: Any) -> None:
    """JSON escapes can decode to lone surrogates even in UTF-8 files."""
    # Iterator frames retain only the currently open containers. Pushing
    # every child at once requires a second wide collection of references.
    pending = [iter((value,))]
    while pending:
        for item in pending[-1]:
            if isinstance(item, str):
                # ASCII already consists of valid UTF-8 scalars.
                if item.isascii():
                    continue
                try:
                    item.encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise PatternToolError("manifest contains an unpaired Unicode surrogate") from exc
            elif isinstance(item, dict):
                pending.append(chain(item.keys(), item.values()))
                break
            elif isinstance(item, list):
                pending.append(iter(item))
                break
        else:
            pending.pop()


def load_patterns(*, allow_invalid: bool = False) -> list[dict[str, Any]]:
    # Preserve literal glob matching (including filesystem-dependent case
    # matching), then recover dangling links omitted by Python 3.10/3.11.
    manifests = set(SKILLS_ROOT.glob(f"*/references/{MANIFEST_NAME}"))
    for references in SKILLS_ROOT.glob("*/references"):
        candidate = references / MANIFEST_NAME
        if candidate in manifests:
            continue
        # Ordinary references can contain many unrelated resources. Only
        # enumerate siblings if a dangling literal link might need recovery.
        try:
            if not candidate.is_symlink() or candidate.exists():
                continue
        except OSError:
            pass  # Fall back to the previous wildcard lookup on stat errors.
        # Match the actual entry name, not a case-insensitive literal lookup.
        manifests.update(
            path for path in references.glob("*")
            if path.name == MANIFEST_NAME and path.is_symlink() and not path.exists()
        )
    patterns: list[dict[str, Any]] = []
    for path in sorted(manifests):
        if not path.is_file():
            raise PatternToolError(f"{path}: manifest path is not a file")
        try:
            # Strip an optional UTF-8 signature before parsing JSON.
            data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=manifest_object)
            validate_unicode_scalars(data)
        except PatternToolError as exc:
            raise PatternToolError(f"{path}: {exc}") from exc
        except UnicodeDecodeError as exc:
            raise PatternToolError(f"{path}: manifest is not valid UTF-8") from exc
        except OSError as exc:
            raise PatternToolError(f"{path}: cannot read manifest: {exc.strerror or exc}") from exc
        except (ValueError, RecursionError) as exc:
            # The decoder also raises ValueError for integers beyond the
            # interpreter's digit limit and RecursionError for deep nesting.
            raise PatternToolError(f"{path}: invalid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise PatternToolError(f"{path}: root must be an object")
        # Never let on-disk properties collide with the helper's private paths.
        for key in data:
            if key.startswith("_"):
                raise PatternToolError(f"{path}: unexpected manifest field: {key}")
        skill_dir = path.parents[1]
        if not allow_invalid:
            errors = validate_manifest_fields(data, skill_dir=skill_dir)
            if errors:
                raise PatternToolError(f"{path}: " + "; ".join(errors))
        data["_manifest_path"] = str(path)
        data["_skill_dir"] = str(skill_dir)
        data["_skill_path"] = str(skill_dir / "SKILL.md")
        patterns.append(data)
    if not patterns:
        raise PatternToolError(f"no {MANIFEST_NAME} files found under {SKILLS_ROOT}")
    # Check the whole catalog before list/search emits any rows or show picks a source.
    sources: dict[str, str] = {}
    for pattern in patterns:
        pattern_id = pattern.get("id")
        if not isinstance(pattern_id, str):
            continue  # validate_pattern reports malformed or missing IDs
        if pattern_id in sources:
            raise PatternToolError(
                f"duplicate pattern id {pattern_id}: {sources[pattern_id]} and {pattern['_manifest_path']}"
            )
        sources[pattern_id] = pattern["_manifest_path"]
    return patterns


def list_patterns() -> int:
    for pattern in load_patterns():
        print(f"{pattern['id']}\t{pattern['maturity']}\t{pattern['skill']}\t{pattern['title']}")
    return 0


def search_text(value: str) -> str:
    # ASCII already has canonical ordering in both normalization forms.
    if value.isascii():
        return value.casefold()
    # Canonical ordering must precede case folding: some combining marks
    # (such as Greek ypogegrammeni) fold to spacing characters.
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", value).casefold())


def search_patterns(query: str) -> int:
    # Repeated raw spellings need normalization only once, and equivalent
    # normalized terms need only one substring check per pattern.
    terms = list(dict.fromkeys(search_text(term) for term in dict.fromkeys(query.split())))
    if not terms:
        raise PatternToolError("search query must not be empty")
    matches: list[dict[str, Any]] = []
    for pattern in load_patterns():
        skill_description = read_skill_description(Path(pattern["_skill_path"]))
        haystack = search_text(" ".join(
            [
                pattern.get("id", ""),
                pattern.get("skill", ""),
                pattern.get("title", ""),
                pattern.get("summary", ""),
                pattern.get("category", ""),
                skill_description,
                " ".join(pattern.get("tags", [])),
                " ".join(pattern.get("capabilities", [])),
            ]
        ))
        if all(term in haystack for term in terms):
            matches.append(pattern)
    # A later source read may fail; only emit results after all reads succeed.
    for pattern in matches:
        print(f"{pattern['id']}\t{pattern['skill']}\t{pattern['summary']}")
    return 0


def validate_patterns() -> int:
    failed = False
    for pattern in load_patterns(allow_invalid=True):
        errors = validate_pattern(pattern)
        path = pattern.get("_manifest_path", pattern.get("id", "<unknown>"))
        if errors:
            failed = True
            print(f"{path}: invalid", file=sys.stderr)
            for error in errors:
                print(f"  - {error}", file=sys.stderr)
        else:
            print(f"{path}: valid")
    return 1 if failed else 0


def show_pattern(pattern_id: str) -> int:
    pattern = find_pattern(pattern_id)
    errors = validate_pattern(pattern)
    if errors:
        raise PatternToolError("cannot show invalid pattern: " + "; ".join(errors))
    public = {key: value for key, value in pattern.items() if not key.startswith("_")}
    # Write the formatted manifest incrementally rather than retaining a
    # second full-size JSON string alongside the parsed catalog.
    # Restricted encodings keep the former single-write behavior: an
    # unencodable value should not leave a partial manifest on stdout.
    if getattr(sys.stdout, "encoding", None) == "utf-8":
        json.dump(public, sys.stdout, indent=2, ensure_ascii=False)
        print()
    else:
        print(json.dumps(public, indent=2, ensure_ascii=False))
    print(f"source_skill: {pattern['_skill_path']}")
    return 0


def find_pattern(pattern_id: str) -> dict[str, Any]:
    full_id = pattern_id if pattern_id.startswith("agent-pattern.") else f"agent-pattern.{pattern_id}"
    patterns = load_patterns()
    for pattern in patterns:
        if pattern["id"] == pattern_id:
            return pattern
    for pattern in patterns:
        if pattern["id"] == full_id or pattern["id"].removeprefix("agent-pattern.") == pattern_id:
            return pattern
    raise PatternToolError(f"pattern not found: {pattern_id}")


def validate_manifest_fields(pattern: dict[str, Any], *, skill_dir: Path | None = None) -> list[str]:
    errors: list[str] = []
    manifest_keys = {key for key in pattern if not key.startswith("_")}
    for field in sorted(REQUIRED_MANIFEST_FIELDS - manifest_keys):
        errors.append(f"missing required manifest field: {field}")
    for field in sorted(FORBIDDEN_MANIFEST_FIELDS & manifest_keys):
        errors.append(f"manifest must not duplicate SKILL.md workflow field: {field}")

    for field in sorted(manifest_keys - REQUIRED_MANIFEST_FIELDS - FORBIDDEN_MANIFEST_FIELDS):
        errors.append(f"unexpected manifest field: {field}")

    pattern_id = pattern.get("id")
    if not isinstance(pattern_id, str) or not re.fullmatch(r"agent-pattern\.[a-z0-9_.-]+\.v[0-9]+", pattern_id):
        errors.append("id must match agent-pattern.<name>.v<number>")
    skill = pattern.get("skill")
    if not isinstance(skill, str) or not re.fullmatch(r"[a-z0-9-]+", skill):
        errors.append("skill must contain only lowercase letters, digits and hyphens")
    if skill_dir is not None and skill != skill_dir.name:
        errors.append(f"skill field must match folder name: {skill_dir.name}")
    for field in ("title", "summary", "category"):
        value = pattern.get(field)
        if not isinstance(value, str) or not value or value.isspace():
            errors.append(f"{field} must be a non-empty string")
        # Keep TSV rows intact for splitlines() readers without allocating
        # a list of lines or rejecting ordinary inline Unicode spaces.
        elif field in ("title", "summary") and any(c in value for c in "\t\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"):
            errors.append(f"{field} must not contain tabs or line breaks")
    for field in ("tags", "capabilities"):
        value = pattern.get(field)
        if not isinstance(value, list) or not value or not all(isinstance(item, str) and item and not item.isspace() for item in value):
            errors.append(f"{field} must be a non-empty list of non-blank strings")
    if not isinstance(pattern.get("requires_human_gate"), bool):
        errors.append("requires_human_gate must be a boolean")
    for field, allowed in (("maturity", VALID_MATURITY), ("risk_level", VALID_RISK_LEVEL)):
        value = pattern.get(field)
        if not isinstance(value, str) or value not in allowed:
            errors.append(f"{field} must be one of {sorted(allowed)}")
    if pattern.get("source") != "SKILL.md":
        errors.append("source must be SKILL.md")
    if pattern.get("maintained_as") != "skill-first":
        errors.append("maintained_as must be skill-first")
    if pattern.get("risk_level") in ("high", "critical") and pattern.get("requires_human_gate") is not True:
        errors.append("high and critical risk manifests must require a human gate")

    return errors


def validate_pattern(pattern: dict[str, Any]) -> list[str]:
    skill_dir = Path(pattern.get("_skill_dir", ""))
    skill_path = Path(pattern.get("_skill_path", ""))
    errors = validate_manifest_fields(pattern, skill_dir=skill_dir)
    errors.extend(validate_source_skill(skill_path, str(pattern.get("skill", ""))))
    return errors


_FRONTMATTER = re.compile(r"^---[ \t]*\n(.*?)\n---[ \t]*\n", re.DOTALL)


# CommonMark 0.31.2 HTML block type 6. Unlike raw-text and literal
# blocks, these tags end at the first blank line, not a closing tag.
_HTML_BLOCK_TAGS = re.compile(
    r" {0,3}</?(?:address|article|aside|base|basefont|blockquote|body|caption|"
    r"center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|"
    r"figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|"
    r"legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p|"
    r"param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|"
    r"ul)(?:[ \t>]|/>|$)",
    re.IGNORECASE | re.ASCII,
)


def skill_section_headings(text: str) -> set[str]:
    return set(iter_skill_section_headings(text))


def iter_skill_section_headings(text: str) -> Iterator[str]:
    """Yield level-two headings outside fenced templates, HTML comments and preformatted examples."""
    frontmatter = _FRONTMATTER.match(text)
    start = frontmatter.end() if frontmatter else 0
    fence = ""
    html_literal_end = ""
    html_raw_closer: re.Pattern[str] | None = None
    html_blank_delimited = False
    # Markdown line endings are CR, LF, or CRLF, not Unicode separators.
    # Scan one physical line at a time instead of retaining a split list
    # and a copy of every line in a potentially large source skill.
    physical_lines = re.compile(r"([^\r\n]*)(?:\r\n|[\r\n]|\Z)")
    fence_closer = re.compile(r" {0,3}(`+|~+)[ \t]*")
    html_blank_line = re.compile(r"[ \t]*")
    structural_prefix = re.compile(r" {0,3}(?:[<`~]|##[ \t])")
    raw_opener = re.compile(r" {0,3}<(pre|textarea|style|script)(?:[ \t>]|$)", re.IGNORECASE | re.ASCII)
    literal_opener = re.compile(r" {0,3}(<!--|<\?|<![A-Za-z]|<!\[CDATA\[)")
    fence_opener = re.compile(r" {0,3}(`{3,}(?!`)(?=[^`]*$)|~{3,})")
    heading_opener = re.compile(r" {0,3}##[ \t]+(.+)")
    for match in physical_lines.finditer(text, start):
        if fence:
            # A code line is otherwise ignored. Test the closing delimiter
            # against its span in the original string without slicing it.
            closer = fence_closer.fullmatch(text, match.start(1), match.end(1))
            if closer and text.startswith(fence, closer.start(1), closer.end(1)):
                fence = ""
            continue
        # Active HTML blocks ignore every line except their own closing
        # condition. Search the original line span to avoid copying content.
        if html_blank_delimited:
            if html_blank_line.fullmatch(text, match.start(1), match.end(1)):
                html_blank_delimited = False
            continue
        if html_raw_closer:
            if html_raw_closer.search(text, match.start(1), match.end(1)):
                html_raw_closer = None
            continue
        if html_literal_end:
            if text.find(html_literal_end, match.start(1), match.end(1)) != -1:
                html_literal_end = ""
            continue
        # Every remaining recognized block or heading starts with one of
        # these markers after at most three ASCII spaces. Ordinary prose
        # needs neither a copied line nor the structural regex checks.
        if not structural_prefix.match(text, match.start(1), match.end(1)):
            continue
        # A whole HTML example can fit on the opening line. Match in
        # place: match() anchors at the span start and $ sees its end.
        left, right = match.span(1)
        # CommonMark raw-text HTML elements continue through blank lines
        # until the matching closing tag, without interpreting Markdown.
        raw_opening = raw_opener.match(text, left, right)
        if raw_opening:
            html_raw_closer = re.compile(rf"</{raw_opening.group(1).lower()}>", re.IGNORECASE | re.ASCII)
            if html_raw_closer.search(text, left, right):
                html_raw_closer = None
            continue
        # CommonMark HTML blocks of types 2–5 (comments, processing
        # instructions, declarations, CDATA) consume physical lines until
        # their own literal end marker, even across blank lines.
        literal_opening = literal_opener.match(text, left, right)
        if literal_opening:
            html_literal_end = {"<!--": "-->", "<?": "?>", "<![CDATA[": "]]>"}.get(
                literal_opening.group(1), ">"
            )
            if text.find(html_literal_end, left, right) != -1:
                html_literal_end = ""
            continue
        if _HTML_BLOCK_TAGS.match(text, left, right):
            html_blank_delimited = True
            continue
        opening = fence_opener.match(text, left, right)
        if opening:
            fence = opening.group(1)
            continue
        heading = heading_opener.match(text, left, right)
        if heading:
            yield "## " + " ".join(heading.group(1).split())


def validate_source_skill(skill_path: Path, expected_name: str) -> list[str]:
    errors: list[str] = []
    if not skill_path.exists():
        return [f"missing source skill: {skill_path}"]
    if not skill_path.is_file():
        return [f"source skill must be a file: {skill_path}"]
    try:
        text = skill_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return [f"source skill is not valid UTF-8: {skill_path}"]
    except OSError as exc:
        return [f"cannot read source skill: {skill_path}: {exc.strerror or exc}"]
    frontmatter = parse_frontmatter(text)
    if frontmatter.get("name") != expected_name:
        errors.append(f"SKILL.md name must be {expected_name}")
    if not frontmatter.get("description", "").strip():
        errors.append("SKILL.md description must not be empty")
    # Validation needs only the missing sections, not an index of every
    # example heading. Keep the original diagnostic order below.
    missing = set(REQUIRED_SKILL_SECTIONS)
    prefixes = [(section, section + " ") for section in REQUIRED_SKILL_SECTIONS]
    for title in iter_skill_section_headings(text):
        # Reject unrelated titles in one check. Lookalikes such as
        # "## Workflows" still need the exact boundary check below.
        if not title.startswith(REQUIRED_SKILL_SECTIONS):
            continue
        for section, prefix in prefixes:
            if title == section or title.startswith(prefix):
                missing.discard(section)
        if not missing:
            break
    for section in REQUIRED_SKILL_SECTIONS:
        if section in missing:
            errors.append(f"SKILL.md missing required section: {section}")
    return errors


def read_skill_description(skill_path: Path) -> str:
    if not skill_path.is_file():
        return ""
    try:
        with skill_path.open(encoding="utf-8-sig") as source:
            prefix = []
            # Read and normalize the opener in bounded chunks. The parser
            # consumes no whitespace from it, even if the line is enormous.
            if source.read(3) == "---":
                while chunk := source.readline(65536):
                    if chunk.strip(" \t\n"):
                        break
                    if chunk.endswith("\n"):
                        prefix.append("---\n")
                        break
            if prefix:
                for line in source:
                    prefix.append(line)
                    # The parser requires a preceding newline after the
                    # opening delimiter, including for empty frontmatter.
                    if len(prefix) > 2 and re.fullmatch(r"---[ \t]*\n", line):
                        break
            # Keep the previous UTF-8 and read-error behavior even when the
            # body cannot contribute to the indexed metadata. Drain it in
            # bounded chunks instead of retaining a complete source string.
            while source.read(65536):
                pass
        text = "".join(prefix)
    except UnicodeDecodeError:
        return ""
    except OSError as exc:
        raise PatternToolError(f"{skill_path}: cannot read source skill: {exc.strerror or exc}") from exc
    return parse_frontmatter(text).get("description", "")


# Match implicit numeric scalars as resolved by the CI-pinned PyYAML
# 6.0.3 skill validator (YAML 1.1). The catalog itself stays stdlib-only.
_PLAIN_YAML_NUMBER = re.compile(
    r"""
    [-+]?(?:0b[01_]+|0[0-7_]+|0|[1-9][0-9_]*|0x[0-9a-fA-F_]+
          |[1-9][0-9_]*(?::[0-5]?[0-9])+)
    |[-+]?[0-9][0-9_]*\.[0-9_]*(?:[eE][-+][0-9]+)?
    |\.[0-9][0-9_]*(?:[eE][-+][0-9]+)?
    |[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+\.[0-9_]*
    |[-+]?\.(?:inf|Inf|INF)
    |\.(?:nan|NaN|NAN)
    """,
    re.VERBOSE,
)

# PyYAML also implicitly resolves plain ISO-like timestamps as dates or
# datetimes. Keep quoted and block scalars, and nonmatching strings.
_PLAIN_YAML_TIMESTAMP = re.compile(
    r"""
    [0-9]{4}-[0-9]{2}-[0-9]{2}
    |[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}
    (?:[Tt]|[ \t]+)[0-9]{1,2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]*)?
    (?:[ \t]*(?:Z|[-+][0-9]{1,2}(?::[0-9]{2})?))?
    """,
    re.VERBOSE,
)


# Other Unicode whitespace (e.g. NBSP or ideographic space) belongs
# to the scalar. Removing it can turn a literal hash into a comment
# or a leading bracket into a flow collection.
_YAML_SEPARATORS = " \t\r\n\x85\u2028\u2029"


def yaml_resolver_fragment(line: str) -> str:
    fragment = line.strip(_YAML_SEPARATORS)
    return re.split(r"(?:^|[ \t\r\n\x85\u2028\u2029]+)#", fragment, maxsplit=1)[0].rstrip(_YAML_SEPARATORS)


def plain_yaml_timestamp(parts: list[str]) -> bool:
    # Fold a single YAML line break (LF or NEL), but keep paragraph/line
    # separators and blank-line runs distinct. Other Unicode whitespace is
    # literal scalar content and cannot be stripped before recognition.
    source = yaml_resolver_fragment("\n".join(parts))
    def fold_break(match: re.Match[str]) -> str:
        breaks = re.sub(r"[ \t]", "", match.group())
        return " " if breaks in {"\n", "\x85"} else "\n"
    source = re.sub(r"[ \t]*[\n\x85\u2028\u2029](?:[ \t]*[\n\x85\u2028\u2029])*[ \t]*",
                    fold_break, source)
    return _PLAIN_YAML_TIMESTAMP.fullmatch(source) is not None


def quoted_line_end(raw: str, fragment: str) -> tuple[str, bool]:
    """Keep a quoted escape's space or tab distinct from an escaped line break."""
    if (len(fragment) - len(fragment.rstrip("\\"))) % 2 == 0:
        return fragment, False
    # strip() removed trailing blanks. Only the first one is escaped;
    # the physical break after it still folds to a separate space.
    following = raw.lstrip()[len(fragment):len(fragment) + 1]
    if following in (" ", "\t"):
        return fragment + following, False
    return fragment, True


def parse_frontmatter(text: str) -> dict[str, str]:
    match = _FRONTMATTER.match(text)
    if not match:
        return {}
    fields: dict[str, str] = {}
    # This helper indexes top-level metadata only. Block scalars are normalized
    # for token search and nonempty checks, not round-tripped as YAML.
    # The source reader normalizes CR and CRLF; Unicode separators stay in scalars.
    lines = dedent(match.group(1)).split("\n")
    block_header = r"[>|](?:[+-]?[1-9]?|[1-9][+-])(?:[ \t]+#.*)?"
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if ":" not in line or line.startswith((" ", "\t", "#")):
            continue
        raw_key, raw_value = line.split(":", 1)
        # Non-YAML spaces are literal key characters. A lookalike key
        # must neither supply missing metadata nor shadow the real field.
        key = raw_key.strip(_YAML_SEPARATORS)
        # YAML permits quoting these top-level field names as well as values.
        if key in {'"name"', "'name'", '"description"', "'description'"}:
            key = key[1:-1]
        # Retain the resolver's unnormalized scalar separately from the
        # lightweight search text, including Unicode padding and skipped
        # whitespace-only continuations.
        # Plain names must match the folder exactly, including literal
        # Unicode spaces that are not YAML separation characters.
        value = raw_value.strip(_YAML_SEPARATORS if key in ("name", "description") else None)
        resolver_source = yaml_resolver_fragment(raw_value) if key == "description" else ""
        resolver_extra = bool(resolver_source) and (not value or value.startswith("#"))
        # Preserve physical separators when deciding whether continuations
        # are a folded timestamp or a string with literal line breaks.
        resolver_line = raw_value
        # A scalar may begin on the next indented line after an empty
        # description key (or its comment). Quoted scalars use the same
        # continuation and decoding logic as inline values below; do not
        # mistake nested collections or top-level metadata for descriptions.
        if key == "description" and (not value or value.startswith("#")):
            next_index = index
            while next_index < len(lines):
                candidate = lines[next_index]
                fragment = candidate.strip(_YAML_SEPARATORS)
                if not fragment or fragment.startswith("#"):
                    if candidate.startswith(" ") and yaml_resolver_fragment(candidate):
                        resolver_extra = True
                    next_index += 1
                    continue
                if candidate.startswith(" ") and (
                    re.fullmatch(block_header, fragment)
                    or re.fullmatch(r"'(?:[^']|'')*(?:'(?:[ \t]+#.*)?)?", fragment)
                    or re.fullmatch(r'"(?:[^"\\]|\\.)*(?:\\|"(?:[ \t]+#.*)?)?', fragment)
                ):
                    value = fragment
                    resolver_line = candidate
                    index = next_index + 1
                    break
                plain = yaml_resolver_fragment(fragment)
                if (candidate.startswith(" ") and plain
                        and not plain.startswith(("[", "{", "&", "*", "!", "|", ">", "'", '"',
                                                  "- ", "? ", ": "))
                        and plain not in {"-", "?", ":"}
                        and not re.search(r":(?:[ \t]|$)", plain)):
                    value = fragment
                    resolver_source = plain
                    resolver_line = candidate
                    index = next_index + 1
                break
        # A flow collection is not a scalar description. In particular,
        # do not index its entries or treat its opening marker as nonempty
        # text; quoted or block-scalar brackets remain literal characters.
        if key == "description" and value.startswith(("[", "{")):
            fields[key] = ""
            continue
        # An open single-quoted description can span physical lines. Fold
        # whitespace for the index, but only consume a complete scalar.
        if key == "description" and re.fullmatch(r"'(?:[^']|'')*", value):
            parts = [value]
            next_index = index
            while next_index < len(lines):
                candidate = lines[next_index]
                fragment = candidate.strip()
                if fragment and not candidate.startswith(" "):
                    break
                if re.fullmatch(r"(?:[^']|'')*'(?:[ \t]+#.*)?", fragment):
                    value = " ".join(parts + [fragment])
                    index = next_index + 1
                    break
                if not re.fullmatch(r"(?:[^']|'')*", fragment):
                    break
                if fragment:
                    parts.append(fragment)
                next_index += 1
        # Double-quoted scalars fold physical breaks too, except an escaped
        # break joins directly to the next line. Decode YAML escapes below.
        if key in ("name", "description") and re.fullmatch(r'"(?:[^"\\]|\\.)*\\?', value):
            first, escaped = quoted_line_end(resolver_line, value)
            name_fragment = r'(?:[^"\\]|\\(?:x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}))*\\'
            escaped = escaped and (key != "name" or (resolver_line.endswith("\\") and re.fullmatch('"' + name_fragment, first)))
            parts = [first]
            next_index = index
            while next_index < len(lines):
                candidate = lines[next_index]
                fragment = candidate.strip(" \t") if key == "name" else candidate.strip()
                if (fragment and not candidate.startswith(" ")) or (key == "name" and (not escaped or not fragment)):
                    break
                # The preceding prefix is already a valid open scalar.
                # Removing an escaped line break leaves an even slash run;
                # otherwise a space separates the fragments. Validate only
                # the new fragment, then join once if a closing quote occurs.
                if escaped:
                    parts[-1] = parts[-1][:-1]
                fragment, next_escaped = quoted_line_end(candidate, fragment)
                parts.append(fragment if escaped else " " + fragment)
                if re.fullmatch(r'(?:[^"\\]|\\.)*"(?:[ \t]+#.*)?', fragment):
                    value = "".join(parts)
                    index = next_index + 1
                    break
                if not re.fullmatch(r'(?:[^"\\]|\\.)*\\?', fragment):
                    break
                escaped = next_escaped and (key != "name" or (candidate.endswith("\\") and re.fullmatch(name_fragment, fragment)))
                next_index += 1
        if re.fullmatch(block_header, value):
            parts = []
            # YAML block content ends at a smaller indentation. Comments
            # there are outside the scalar; same-indent hashes are literal.
            explicit = re.search(r"[1-9]", value.split()[0])
            indent = int(explicit.group()) if explicit else None
            while index < len(lines):
                line = lines[index]
                if line.strip():
                    spaces = len(line) - len(line.lstrip(" "))
                    if spaces == 0 or (indent is not None and spaces < indent):
                        break
                    if indent is None:
                        indent = spaces
                    parts.append(line.strip())
                index += 1
            fields[key] = " ".join(parts)
        elif quoted := re.fullmatch(r"'((?:[^']|'')*)'(?:[ \t]+#.*)?", value):
            fields[key] = quoted.group(1).replace("''", "'")
        elif quoted := re.fullmatch(r'"((?:[^"\\]|\\.)*)"(?:[ \t]+#.*)?', value):
            # YAML single-character escapes, including named Unicode whitespace.
            escapes = {
                "0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t",
                "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b",
                "N": "\x85", "_": "\u00a0", "L": "\u2028", "P": "\u2029",
            }

            def decode_escape(escape: re.Match[str]) -> str:
                token = escape.group(1)
                if token[0] in "xuU":
                    codepoint = int(token[1:], 16)
                    if codepoint > 0x10FFFF or 0xD800 <= codepoint <= 0xDFFF:
                        return escape.group(0)
                    return chr(codepoint)
                return escapes.get(token, token)

            fields[key] = re.sub(
                r'\\(["\\0abtnvfreN_LP/ \t]|x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8})',
                decode_escape,
                quoted.group(1),
            )
        elif value.startswith(('"', "'")):
            # Incomplete quoted names cannot certify an exact folder match.
            fields[key] = "" if key == "name" else value.strip('"')
        else:
            # Match the resolver even for NEL, LS and PS breaks, which the
            # source reader leaves inside a single physical line.
            plain = (resolver_source if key == "description"
                     else re.split(r"(?:^|[ \t]+)#", value, maxsplit=1)[0])
            # Only date-prefixed plain scalars can be implicit timestamps.
            # Preserve their raw continuations independently of search text.
            timestamp_parts = [resolver_line] if re.match(r"[0-9]{4}-", resolver_source) else None
            # Plain names and descriptions can continue on indented lines.
            # Restrict this to scalar text, not flow collections, tags, anchors
            # or other YAML forms that this lightweight index cannot decode.
            if key in ("name", "description") and plain and plain == value and not plain.startswith(
                ("[", "{", "&", "*", "!", "|", ">", "- ", "? ", ": ")
            ):
                parts = [plain]
                while index < len(lines):
                    line = lines[index]
                    if not line.strip(_YAML_SEPARATORS if key == "name" else None):
                        if line.startswith(" ") and yaml_resolver_fragment(line):
                            resolver_extra = True
                        if timestamp_parts is not None:
                            timestamp_parts.append(line)
                        index += 1
                        continue
                    if not line.startswith(" "):
                        break
                    continuation = line.strip(_YAML_SEPARATORS)
                    fragment = yaml_resolver_fragment(continuation)
                    if not fragment or re.search(r":(?:[ \t]|$)", fragment):
                        break
                    parts.append(fragment)
                    if timestamp_parts is not None:
                        timestamp_parts.append(line)
                    index += 1
                    if fragment != continuation:
                        break
                plain = " ".join(parts)
            # The pinned skill validator resolves YAML's plain boolean
            # spellings to booleans, not descriptions. Keep quoted, block
            # and mixed-case spellings as strings, like the validator.
            if (key == "description" and not resolver_extra
                    and resolver_source == plain and plain in {
                "true", "True", "TRUE", "false", "False", "FALSE",
                "yes", "Yes", "YES", "no", "No", "NO",
                "on", "On", "ON", "off", "Off", "OFF",
            }):
                plain = ""
            if (key == "description" and not resolver_extra
                    and _PLAIN_YAML_NUMBER.fullmatch(yaml_resolver_fragment(plain))
                    and _PLAIN_YAML_NUMBER.fullmatch(resolver_source)):
                plain = ""
            if (timestamp_parts is not None and not resolver_extra
                    and plain_yaml_timestamp(timestamp_parts)):
                plain = ""
            if plain in {"~", "null", "Null", "NULL"} and (
                key != "description" or (not resolver_extra and resolver_source == plain)
            ):
                plain = ""
            fields[key] = plain
    return fields


if __name__ == "__main__":
    raise SystemExit(main())
