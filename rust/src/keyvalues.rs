use std::borrow::Cow;
use std::collections::{BTreeMap, HashMap, HashSet};
use regex::Regex;

pub const PROMOTIONAL_DESCRIPTION: &str = "DOWNLOAD MODS ON DOTATHOUGHTS YOUTUBE";
pub const BLOCKS_TO_SWAP: [&str; 2] = ["visuals", "portraits"];

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MergeStats {
    pub official_items: usize,
    pub mod_items: usize,
    pub common: usize,
    pub patched: usize,
    pub added: usize,
    pub unchanged: usize,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum TokenKind {
    String,
    Brace,
    Bare,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Token<'a> {
    kind: TokenKind,
    value: &'a str,
}

fn tokens<'a>(line: &'a str) -> Vec<Token<'a>> {
    let bytes = line.as_bytes();
    let mut result = Vec::new();
    let mut i = 0usize;
    let len = bytes.len();

    while i < len {
        let b = bytes[i];
        if b.is_ascii_whitespace() {
            i += 1;
            continue;
        }
        if b == b'"' {
            let start = i + 1;
            i += 1;
            while i < len {
                if bytes[i] == b'\\' && i + 1 < len {
                    i += 2;
                    continue;
                }
                if bytes[i] == b'"' {
                    break;
                }
                i += 1;
            }
            if i < len && bytes[i] == b'"' {
                result.push(Token {
                    kind: TokenKind::String,
                    value: &line[start..i],
                });
                i += 1;
                continue;
            } else {
                // Unmatched quote: treat rest as bare token
                result.push(Token {
                    kind: TokenKind::Bare,
                    value: &line[start - 1..],
                });
                break;
            }
        }
        if b == b'{' || b == b'}' {
            result.push(Token {
                kind: TokenKind::Brace,
                value: &line[i..i + 1],
            });
            i += 1;
            continue;
        }
        if b == b'/' && i + 1 < len && bytes[i + 1] == b'/' {
            break;
        }
        let start = i;
        while i < len && !bytes[i].is_ascii_whitespace() && bytes[i] != b'{' && bytes[i] != b'}' && bytes[i] != b'"' {
            i += 1;
        }
        let bare = &line[start..i];
        if bare.starts_with("//") {
            break;
        }
        result.push(Token {
            kind: TokenKind::Bare,
            value: bare,
        });
    }
    result
}

fn brace_delta(line: &str) -> isize {
    let mut delta = 0isize;
    for tok in tokens(line) {
        if tok.kind == TokenKind::Brace {
            if tok.value == "{" {
                delta += 1;
            } else {
                delta -= 1;
            }
        }
    }
    delta
}

pub fn fix_kv_format<'a>(text: &'a str) -> Cow<'a, str> {
    if text.bytes().filter(|&b| b == b'\n').count() >= 10 {
        return Cow::Borrowed(text);
    }

    let mut all_tokens = Vec::new();
    for line in text.lines() {
        all_tokens.extend(tokens(line));
    }

    let mut output: Vec<String> = Vec::with_capacity(all_tokens.len());
    let mut depth = 0usize;
    let mut index = 0usize;

    while index < all_tokens.len() {
        let tok = all_tokens[index];
        if tok.kind == TokenKind::Brace && tok.value == "}" {
            depth = depth.saturating_sub(1);
            output.push(format!("{}}}", "\t".repeat(depth)));
            index += 1;
            continue;
        }
        if tok.kind == TokenKind::Brace && tok.value == "{" {
            output.push(format!("{}{{", "\t".repeat(depth)));
            depth += 1;
            index += 1;
            continue;
        }

        let rendered = if tok.kind == TokenKind::String {
            format!("\"{}\"", tok.value)
        } else {
            tok.value.to_string()
        };

        if index + 1 < all_tokens.len()
            && all_tokens[index + 1] == (Token { kind: TokenKind::Brace, value: "{" })
        {
            let indent = "\t".repeat(depth);
            output.push(format!("{indent}{rendered}"));
            output.push(format!("{indent}{{"));
            depth += 1;
            index += 2;
        } else if index + 1 < all_tokens.len()
            && all_tokens[index + 1].value != "{"
            && all_tokens[index + 1].value != "}"
        {
            let next_tok = all_tokens[index + 1];
            let next_rendered = if next_tok.kind == TokenKind::String {
                format!("\"{}\"", next_tok.value)
            } else {
                next_tok.value.to_string()
            };
            output.push(format!("{}{rendered}\t\t{next_rendered}", "\t".repeat(depth)));
            index += 2;
        } else {
            output.push(format!("{}{rendered}", "\t".repeat(depth)));
            index += 1;
        }
    }

    let mut joined = output.join("\n");
    joined.push('\n');
    Cow::Owned(joined)
}

fn find_items_section(lines: &[&str]) -> Result<(usize, usize), String> {
    let mut waiting = false;
    let mut open_line: Option<usize> = None;
    let mut depth: isize = 0;

    for (index, line) in lines.iter().enumerate() {
        let toks = tokens(line);
        if !waiting && toks.iter().any(|t| t.kind == TokenKind::String && t.value == "items") {
            waiting = true;
        }
        if waiting {
            let mut opens = 0isize;
            let mut closes = 0isize;
            for t in &toks {
                if t.kind == TokenKind::Brace {
                    if t.value == "{" {
                        opens += 1;
                    } else {
                        closes += 1;
                    }
                }
            }
            if open_line.is_none() && opens > 0 {
                open_line = Some(index);
                depth = opens - closes;
                if depth == 0 {
                    return Ok((index, index));
                }
            } else if let Some(ol) = open_line {
                depth += opens - closes;
                if depth == 0 {
                    return Ok((ol, index));
                }
            }
        }
    }
    Err("Could not find the \"items\" section in items_game.txt".to_string())
}

fn item_spans<'a>(
    lines: &[&'a str],
    section_open: usize,
    section_close: usize,
) -> Vec<(&'a str, usize, usize)> {
    let mut result = Vec::new();
    let mut depth = 0isize;
    let mut active_id: Option<&'a str> = None;
    let mut active_start = 0usize;
    let mut active_depth = 0isize;
    let mut saw_open = false;

    for index in (section_open + 1)..section_close {
        let toks = tokens(lines[index]);
        let mut first_string: Option<&'a str> = None;
        let mut opens = 0isize;
        let mut closes = 0isize;
        for t in toks {
            match t.kind {
                TokenKind::String if first_string.is_none() => first_string = Some(t.value),
                TokenKind::Brace if t.value == "{" => opens += 1,
                TokenKind::Brace => closes += 1,
                _ => {}
            }
        }
        let delta = opens - closes;
        if depth == 0 && active_id.is_none() {
            if let Some(s) = first_string {
                if !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()) {
                    active_id = Some(s);
                    active_start = index;
                    active_depth = 0;
                    saw_open = false;
                }
            }
        }
        if active_id.is_some() {
            if opens > 0 {
                saw_open = true;
            }
            active_depth += delta;
        }
        depth += delta;
        if let Some(id) = active_id {
            if saw_open && active_depth == 0 {
                result.push((id, active_start, index));
                active_id = None;
            }
        }
    }
    result
}

fn direct_layout<'a>(
    block: &[&'a str],
) -> (
    HashMap<&'a str, (usize, &'a str)>,
    HashMap<&'a str, (usize, usize)>,
    usize,
) {
    let first_open = block.iter().position(|line| {
        tokens(line)
            .iter()
            .any(|t| t.kind == TokenKind::Brace && t.value == "{")
    });
    let Some(first_open) = first_open else {
        return (HashMap::new(), HashMap::new(), block.len());
    };

    let mut depth = brace_delta(block[first_open]);
    let mut scalars: HashMap<&'a str, (usize, &'a str)> = HashMap::new();
    let mut blocks: HashMap<&'a str, (usize, usize)> = HashMap::new();
    let mut index = first_open + 1;

    while index < block.len() {
        let toks = tokens(block[index]);
        let strings: Vec<&'a str> = toks
            .iter()
            .filter(|t| t.kind == TokenKind::String)
            .map(|t| t.value)
            .collect();
        let opens = toks
            .iter()
            .filter(|t| t.kind == TokenKind::Brace && t.value == "{")
            .count() as isize;
        let closes = toks
            .iter()
            .filter(|t| t.kind == TokenKind::Brace && t.value == "}")
            .count() as isize;

        if depth == 1 && !strings.is_empty() {
            let key = strings[0];
            if strings.len() >= 2 && opens == 0 {
                scalars.insert(key, (index, strings[1]));
            } else {
                let mut probe = index;
                let mut nested_depth = 0isize;
                let mut found_open = false;
                while probe < block.len() {
                    let delta_toks = tokens(block[probe]);
                    let nested_opens = delta_toks
                        .iter()
                        .filter(|t| t.kind == TokenKind::Brace && t.value == "{")
                        .count() as isize;
                    let nested_closes = delta_toks
                        .iter()
                        .filter(|t| t.kind == TokenKind::Brace && t.value == "}")
                        .count() as isize;
                    if nested_opens > 0 {
                        found_open = true;
                    }
                    if found_open {
                        nested_depth += nested_opens - nested_closes;
                        if nested_depth == 0 {
                            blocks.insert(key, (index, probe));
                            break;
                        }
                    }
                    probe += 1;
                }
                if found_open && blocks.contains_key(key) {
                    for consumed in index..=probe {
                        depth += brace_delta(block[consumed]);
                    }
                    index = probe + 1;
                    continue;
                }
            }
        }
        depth += opens - closes;
        if depth == 0 {
            return (scalars, blocks, index);
        }
        index += 1;
    }

    (scalars, blocks, block.len())
}

fn quote_kv(value: &str) -> String {
    value.replace('\\', r"\\").replace('"', r#"\""#)
}

fn rename_asset_modifier(lines: &[&str], re: &Regex) -> Vec<String> {
    lines
        .iter()
        .map(|line| {
            let (raw, newline) = if let Some(stripped) = line.strip_suffix('\n') {
                (stripped, "\n")
            } else {
                (*line, "")
            };
            let replaced = re.replace(raw, "${1}\"asset_modifier0\"${2}");
            format!("{replaced}{newline}")
        })
        .collect()
}

pub fn patch_item(
    official: &[&str],
    modded: &[&str],
    asset_mod_re: &Regex,
) -> (Vec<String>, bool) {
    let (official_scalars, official_blocks, official_close) = direct_layout(official);
    let (mod_scalars, mod_blocks, _) = direct_layout(modded);
    let mut changes: Vec<(usize, usize, Vec<String>)> = Vec::new();
    let any_newline = official.iter().any(|l| l.ends_with('\n'));

    for (key, (_mod_line, mod_value)) in &mod_scalars {
        if *key == "item_description" && *mod_value == PROMOTIONAL_DESCRIPTION {
            continue;
        }
        if let Some((line_index, current_val)) = official_scalars.get(key) {
            if current_val != mod_value {
                let line = official[*line_index];
                let ws_len = line
                    .bytes()
                    .take_while(|b| b.is_ascii_whitespace() && *b != b'\n')
                    .count();
                let indent = &line[..ws_len];
                let ending = if line.ends_with('\n') { "\n" } else { "" };
                changes.push((
                    *line_index,
                    *line_index,
                    vec![format!(
                        "{indent}\"{}\"\t\t\"{}\"{ending}",
                        quote_kv(key),
                        quote_kv(mod_value)
                    )],
                ));
            }
        } else {
            let ending = if any_newline { "\n" } else { "" };
            let insert_start = official_close;
            let insert_end = official_close.saturating_sub(1);
            // Sentinel: empty slice insertion before official_close
            changes.push((
                insert_start,
                insert_end,
                vec![format!(
                    "\t\t\t\"{}\"\t\t\"{}\"{ending}",
                    quote_kv(key),
                    quote_kv(mod_value)
                )],
            ));
        }
    }

    for block_name in BLOCKS_TO_SWAP {
        let Some((mod_start, mod_end)) = mod_blocks.get(block_name) else {
            continue;
        };
        let replacement = rename_asset_modifier(&modded[*mod_start..=*mod_end], asset_mod_re);
        if let Some((start, end)) = official_blocks.get(block_name) {
            let existing = &official[*start..=*end];
            let same = existing.len() == replacement.len()
                && existing.iter().zip(replacement.iter()).all(|(a, b)| *a == b);
            if !same {
                changes.push((*start, *end, replacement));
            }
        } else {
            changes.push((official_close, official_close.saturating_sub(1), replacement));
        }
    }

    if changes.is_empty() {
        return (official.iter().map(|s| (*s).to_string()).collect(), false);
    }

    let mut output: Vec<String> = official.iter().map(|s| (*s).to_string()).collect();
    changes.sort_by(|a, b| b.0.cmp(&a.0));
    for (start, end, replacement) in changes {
        if end < start {
            output.splice(start..start, replacement);
        } else {
            output.splice(start..=end, replacement);
        }
    }

    let changed = output.len() != official.len()
        || output.iter().zip(official.iter()).any(|(a, b)| a != *b);
    (output, changed)
}

pub fn merge_items_game(official_text: &str, mod_text: &str) -> Result<(String, MergeStats), String> {
    let official_fixed = fix_kv_format(official_text);
    let mod_fixed = fix_kv_format(mod_text);

    let official_lines: Vec<&str> = official_fixed.split_inclusive('\n').collect();
    let mod_lines: Vec<&str> = mod_fixed.split_inclusive('\n').collect();

    let (official_open, official_close) = find_items_section(&official_lines)?;
    let (mod_open, mod_close) = find_items_section(&mod_lines)?;

    let official_spans_vec = item_spans(&official_lines, official_open, official_close);
    let mod_spans_vec = item_spans(&mod_lines, mod_open, mod_close);

    if official_spans_vec.is_empty() || mod_spans_vec.is_empty() {
        return Err("Could not find items in one or both files".to_string());
    }

    let mut official_map: HashMap<&str, (usize, usize)> =
        HashMap::with_capacity(official_spans_vec.len());
    for (id, s, e) in &official_spans_vec {
        official_map.insert(*id, (*s, *e));
    }

    let mut mod_map: HashMap<&str, (usize, usize)> = HashMap::with_capacity(mod_spans_vec.len());
    let mut mod_order: Vec<&str> = Vec::with_capacity(mod_spans_vec.len());
    for (id, s, e) in &mod_spans_vec {
        if mod_map.insert(*id, (*s, *e)).is_none() {
            mod_order.push(*id);
        }
    }

    let asset_mod_re = Regex::new(r#"^(\s*)"asset_modifier"(\s*)$"#).expect("valid regex");

    let mut common_ids: Vec<&str> = Vec::new();
    let mut added_ids: Vec<&str> = Vec::new();
    for id in &mod_order {
        if official_map.contains_key(id) {
            common_ids.push(*id);
        } else {
            added_ids.push(*id);
        }
    }

    let mut replacements: Vec<(usize, usize, Vec<String>)> = Vec::new();
    let mut patched = 0usize;
    let mut unchanged = 0usize;

    for id in &common_ids {
        let (os, oe) = official_map[id];
        let (ms, me) = mod_map[id];
        let (merged, changed) =
            patch_item(&official_lines[os..=oe], &mod_lines[ms..=me], &asset_mod_re);
        if changed {
            replacements.push((os, oe, merged));
            patched += 1;
        } else {
            unchanged += 1;
        }
    }

    if !added_ids.is_empty() {
        let mut additions = Vec::new();
        for id in &added_ids {
            let (s, e) = mod_map[id];
            for line in &mod_lines[s..=e] {
                additions.push((*line).to_string());
            }
        }
        replacements.push((official_close, official_close.saturating_sub(1), additions));
    }

    let mut output: Vec<String> = official_lines.iter().map(|s| (*s).to_string()).collect();
    replacements.sort_by(|a, b| b.0.cmp(&a.0));
    for (start, end, replacement) in replacements {
        if end < start {
            output.splice(start..start, replacement);
        } else {
            output.splice(start..=end, replacement);
        }
    }

    let mut seen_mod = HashSet::new();
    let mod_unique = mod_spans_vec
        .iter()
        .filter(|(id, _, _)| seen_mod.insert(*id))
        .count();
    let seen_off: BTreeMap<&str, ()> = official_spans_vec.iter().map(|(id, _, _)| (*id, ())).collect();

    let stats = MergeStats {
        official_items: seen_off.len(),
        mod_items: mod_unique,
        common: common_ids.len(),
        patched,
        added: added_ids.len(),
        unchanged,
    };
    Ok((output.concat(), stats))
}

#[cfg(test)]
pub mod tests {
    use super::*;

    pub const OFFICIAL_SAMPLE: &str = r#""items_game"
{
    "items"
    {
        "100"
        {
            "name"        "official_name"
            "item_description"        "Official description"
            "visuals"
            {
                "skin"        "default"
            }
        }
        "200"
        {
            "name"        "new_official_item"
        }
    }
}
"#;

    pub const MODDED_SAMPLE: &str = r#""items_game"
{
    "items"
    {
        "100"
        {
            "name"        "custom_name"
            "item_description"        "DOWNLOAD MODS ON DOTATHOUGHTS YOUTUBE"
            "visuals"
            {
                "asset_modifier"
                {
                    "type"        "particle"
                }
            }
        }
        "300"
        {
            "name"        "mod_only_item"
        }
    }
}
"#;

    #[test]
    fn merge_preserves_official_and_applies_mod_changes() {
        let (merged, stats) = merge_items_game(OFFICIAL_SAMPLE, MODDED_SAMPLE).unwrap();
        assert!(merged.contains("\"custom_name\""));
        assert!(merged.contains("\"Official description\""));
        assert!(!merged.contains("DOWNLOAD MODS"));
        assert!(merged.contains("\"asset_modifier0\""));
        assert!(merged.contains("\"new_official_item\""));
        assert!(merged.contains("\"mod_only_item\""));
        assert_eq!(stats.official_items, 2);
        assert_eq!(stats.mod_items, 2);
        assert_eq!(stats.common, 1);
        assert_eq!(stats.patched, 1);
        assert_eq!(stats.added, 1);
    }

    #[test]
    fn compact_keyvalues_are_expanded() {
        let compact = "\"items_game\" { \"items\" { \"1\" { \"name\" \"value\" } } }";
        let fixed = fix_kv_format(compact);
        assert!(fixed.bytes().filter(|&b| b == b'\n').count() >= 7);
        assert!(fixed.contains("\"name\"\t\t\"value\""));
    }
}
