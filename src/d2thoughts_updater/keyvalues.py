from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass


PROMOTIONAL_DESCRIPTION = "DOWNLOAD MODS ON DOTATHOUGHTS YOUTUBE"
BLOCKS_TO_SWAP = ("visuals", "portraits")
TOKEN_RE = re.compile(r'"((?:\\.|[^"\\])*)"|([{}])|([^\s{}"]+)')
ASSET_MODIFIER_RE = re.compile(r'^(\s*)"asset_modifier"(\s*)$')


@dataclass(frozen=True)
class MergeStats:
    official_items: int
    mod_items: int
    common: int
    patched: int
    added: int
    unchanged: int


def _tokens(line: str) -> list[tuple[str, str]]:
    # Valve comments are line comments. A URL inside quotes is preserved because
    # tokenization stops only when // occurs outside a quoted token.
    result: list[tuple[str, str]] = []
    for match in TOKEN_RE.finditer(line):
        quoted, brace, bare = match.groups()
        if quoted is not None:
            result.append(("string", quoted))
        elif brace:
            result.append(("brace", brace))
        elif bare and bare.startswith("//"):
            break
        elif bare:
            result.append(("bare", bare))
    return result


def _brace_delta(line: str) -> int:
    return sum(1 if value == "{" else -1 for kind, value in _tokens(line) if kind == "brace")


def fix_kv_format(text: str) -> str:
    """Expand compact KeyValues into a predictable line-oriented representation."""
    if text.count("\n") >= 10:
        return text
    tokens = [token for line in text.splitlines() for token in _tokens(line)]
    output: list[str] = []
    depth = 0
    index = 0
    while index < len(tokens):
        kind, value = tokens[index]
        if kind == "brace" and value == "}":
            depth = max(0, depth - 1)
            output.append("\t" * depth + "}")
            index += 1
            continue
        if kind == "brace" and value == "{":
            output.append("\t" * depth + "{")
            depth += 1
            index += 1
            continue

        rendered = f'"{value}"' if kind == "string" else value
        if index + 1 < len(tokens) and tokens[index + 1] == ("brace", "{"):
            output.append("\t" * depth + rendered)
            output.append("\t" * depth + "{")
            depth += 1
            index += 2
        elif index + 1 < len(tokens) and tokens[index + 1][1] not in ("{", "}"):
            next_kind, next_value = tokens[index + 1]
            next_rendered = f'"{next_value}"' if next_kind == "string" else next_value
            output.append("\t" * depth + rendered + "\t\t" + next_rendered)
            index += 2
        else:
            output.append("\t" * depth + rendered)
            index += 1
    return "\n".join(output) + "\n"


def _find_items_section(lines: list[str]) -> tuple[int, int]:
    waiting = False
    open_line = -1
    depth = 0
    for index, line in enumerate(lines):
        tokens = _tokens(line)
        if not waiting and any(kind == "string" and value == "items" for kind, value in tokens):
            waiting = True
        if waiting:
            opens = sum(value == "{" for kind, value in tokens if kind == "brace")
            closes = sum(value == "}" for kind, value in tokens if kind == "brace")
            if open_line < 0 and opens:
                open_line = index
                depth = opens - closes
                if depth == 0:
                    return open_line, index
            elif open_line >= 0:
                depth += opens - closes
                if depth == 0:
                    return open_line, index
    raise ValueError('Could not find the "items" section in items_game.txt')


def _item_spans(lines: list[str], section_open: int, section_close: int) -> OrderedDict[str, tuple[int, int]]:
    result: OrderedDict[str, tuple[int, int]] = OrderedDict()
    depth = 0
    active_id: str | None = None
    active_start = -1
    active_depth = 0
    saw_open = False
    for index in range(section_open + 1, section_close):
        tokens = _tokens(lines[index])
        strings = [value for kind, value in tokens if kind == "string"]
        opens = sum(value == "{" for kind, value in tokens if kind == "brace")
        closes = sum(value == "}" for kind, value in tokens if kind == "brace")
        delta = opens - closes

        if depth == 0 and active_id is None and strings and strings[0].isdigit():
            active_id = strings[0]
            active_start = index
            active_depth = 0
            saw_open = False
        if active_id is not None:
            saw_open = saw_open or opens > 0
            active_depth += delta
        depth += delta
        if active_id is not None and saw_open and active_depth == 0:
            result[active_id] = (active_start, index)
            active_id = None
    return result


def _direct_layout(block: list[str]) -> tuple[dict[str, tuple[int, str]], dict[str, tuple[int, int]], int]:
    first_open = next((i for i, line in enumerate(block) if any(t == ("brace", "{") for t in _tokens(line))), None)
    if first_open is None:
        return {}, {}, len(block)
    depth = _brace_delta(block[first_open])
    scalars: dict[str, tuple[int, str]] = {}
    blocks: dict[str, tuple[int, int]] = {}
    index = first_open + 1
    while index < len(block):
        tokens = _tokens(block[index])
        strings = [value for kind, value in tokens if kind == "string"]
        opens = sum(value == "{" for kind, value in tokens if kind == "brace")
        closes = sum(value == "}" for kind, value in tokens if kind == "brace")
        if depth == 1 and strings:
            key = strings[0]
            if len(strings) >= 2 and not opens:
                scalars[key] = (index, strings[1])
            else:
                probe = index
                nested_depth = 0
                found_open = False
                while probe < len(block):
                    delta_tokens = _tokens(block[probe])
                    nested_opens = sum(value == "{" for kind, value in delta_tokens if kind == "brace")
                    nested_closes = sum(value == "}" for kind, value in delta_tokens if kind == "brace")
                    if nested_opens:
                        found_open = True
                    if found_open:
                        nested_depth += nested_opens - nested_closes
                        if nested_depth == 0:
                            blocks[key] = (index, probe)
                            break
                    probe += 1
                if found_open and key in blocks:
                    for consumed in range(index, probe + 1):
                        depth += _brace_delta(block[consumed])
                    index = probe + 1
                    continue
        depth += opens - closes
        if depth == 0:
            return scalars, blocks, index
        index += 1
    return scalars, blocks, len(block)


def _quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _rename_asset_modifier(lines: list[str]) -> list[str]:
    result = []
    for line in lines:
        newline = "\n" if line.endswith("\n") else ""
        raw = line[:-1] if newline else line
        result.append(ASSET_MODIFIER_RE.sub(r'\1"asset_modifier0"\2', raw) + newline)
    return result


def patch_item(official: list[str], modded: list[str]) -> tuple[list[str], bool]:
    official_scalars, official_blocks, official_close = _direct_layout(official)
    mod_scalars, mod_blocks, _ = _direct_layout(modded)
    changes: list[tuple[int, int, list[str]]] = []

    for key, (mod_line, mod_value) in mod_scalars.items():
        if key == "item_description" and mod_value == PROMOTIONAL_DESCRIPTION:
            continue
        current = official_scalars.get(key)
        if current and current[1] != mod_value:
            line_index = current[0]
            indent = re.match(r"\s*", official[line_index]).group(0).replace("\n", "")
            ending = "\n" if official[line_index].endswith("\n") else ""
            changes.append((line_index, line_index, [f'{indent}"{_quote(key)}"\t\t"{_quote(mod_value)}"{ending}']))
        elif current is None:
            indent = "\t\t\t"
            ending = "\n" if any(line.endswith("\n") for line in official) else ""
            changes.append((official_close, official_close - 1, [f'{indent}"{_quote(key)}"\t\t"{_quote(mod_value)}"{ending}']))

    for block_name in BLOCKS_TO_SWAP:
        if block_name not in mod_blocks:
            continue
        mod_start, mod_end = mod_blocks[block_name]
        replacement = _rename_asset_modifier(modded[mod_start : mod_end + 1])
        if block_name in official_blocks:
            start, end = official_blocks[block_name]
            if official[start : end + 1] != replacement:
                changes.append((start, end, replacement))
        else:
            changes.append((official_close, official_close - 1, replacement))

    if not changes:
        return official, False
    output = official[:]
    for start, end, replacement in sorted(changes, key=lambda change: change[0], reverse=True):
        output[start : end + 1] = replacement
    return output, output != official


def merge_items_game(official_text: str, mod_text: str) -> tuple[str, MergeStats]:
    """Apply a mod's item-level customizations to the current official file."""
    official_text = fix_kv_format(official_text)
    mod_text = fix_kv_format(mod_text)
    official_lines = official_text.splitlines(keepends=True)
    mod_lines = mod_text.splitlines(keepends=True)
    official_open, official_close = _find_items_section(official_lines)
    mod_open, mod_close = _find_items_section(mod_lines)
    official_spans = _item_spans(official_lines, official_open, official_close)
    mod_spans = _item_spans(mod_lines, mod_open, mod_close)

    if not official_spans or not mod_spans:
        raise ValueError("Could not find items in one or both files")

    replacements: list[tuple[int, int, list[str]]] = []
    patched = 0
    unchanged = 0
    common_ids = set(official_spans) & set(mod_spans)
    for item_id in common_ids:
        official_start, official_end = official_spans[item_id]
        mod_start, mod_end = mod_spans[item_id]
        merged, changed = patch_item(
            official_lines[official_start : official_end + 1],
            mod_lines[mod_start : mod_end + 1],
        )
        if changed:
            replacements.append((official_start, official_end, merged))
            patched += 1
        else:
            unchanged += 1

    added_ids = [item_id for item_id in mod_spans if item_id not in official_spans]
    if added_ids:
        additions: list[str] = []
        for item_id in added_ids:
            start, end = mod_spans[item_id]
            additions.extend(mod_lines[start : end + 1])
        replacements.append((official_close, official_close - 1, additions))

    output = official_lines[:]
    for start, end, replacement in sorted(replacements, key=lambda change: change[0], reverse=True):
        output[start : end + 1] = replacement
    stats = MergeStats(
        official_items=len(official_spans),
        mod_items=len(mod_spans),
        common=len(common_ids),
        patched=patched,
        added=len(added_ids),
        unchanged=unchanged,
    )
    return "".join(output), stats
