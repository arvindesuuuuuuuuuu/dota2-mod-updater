use std::collections::HashSet;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use crc32fast::Hasher;
use regex::Regex;
use sha1::{Digest, Sha1};

use crate::paths::{
    BRANCH_GAMEINFO_REL, GAMEINFO_REL, find_signatures_path, is_dota_directory, rel_path,
};

pub const DEFAULT_MOD_FOLDER: &str = "Dota2SkinChanger";
pub const KNOWN_MOD_FOLDERS: [&str; 4] = [
    "Dota2SkinChanger",
    "DotaModdingCommunityMods",
    "dota_mods",
    "dota_tempcontent",
];
pub const OFFICIAL_SEARCH_TARGETS: [&str; 7] = [
    "dota",
    "core",
    "dota_lv",
    "dota_addons",
    "dota_core",
    "dota_*LANGUAGE*",
    "dota_*LANGUAGE*_addons",
];
pub const PATCH_MARKER: &str = "Patched by Dota 2 Mod Updater";
pub const FOREIGN_MARKERS: [&str; 3] = [
    PATCH_MARKER,
    "Patched by DotaModdingCommunity Patcher",
    "Dota 2 Mod Manager",
];
pub const SIGNATURE_ENTRY_PREFIX: &str = r"...\..\..\dota\gameinfo_branchspecific.gi";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FileHashes {
    pub sha1: String,
    pub crc32: String,
}

#[allow(dead_code)]
#[derive(Debug, Clone)]
pub struct MatchmakingStatus {
    pub dota_directory: PathBuf,
    pub mod_folder: String,
    pub mod_vpk_path: PathBuf,
    pub mod_vpk_exists: bool,
    pub dota_running: bool,
    pub branch_exists: bool,
    pub gameinfo_exists: bool,
    pub signatures_exists: bool,
    pub branch_patched: bool,
    pub active_mod_folders: Vec<String>,
    pub gameinfo_polluted: bool,
    pub signatures_valid: bool,
    pub search_paths_current: bool,
    pub vanilla_verified: bool,
    pub healthy_for_matchmaking: bool,
    pub state_code: String,
    pub summary: String,
}

#[allow(dead_code)]
#[derive(Debug, Clone)]
pub struct MatchmakingResult {
    pub action: String,
    pub dota_directory: PathBuf,
    pub mod_folder: String,
    pub branch_path: PathBuf,
    pub gameinfo_path: PathBuf,
    pub signatures_path: Option<PathBuf>,
    pub mod_directory: Option<PathBuf>,
    pub backups_updated: Vec<PathBuf>,
    pub branch_hashes: FileHashes,
    pub status: MatchmakingStatus,
}

fn is_official_target(target: &str) -> bool {
    OFFICIAL_SEARCH_TARGETS.contains(&target)
}

fn is_reserved_mod_name(name: &str) -> bool {
    let lower = name.to_ascii_lowercase();
    OFFICIAL_SEARCH_TARGETS
        .iter()
        .any(|t| t.to_ascii_lowercase() == lower)
        || lower == "bin"
        || lower == "platform"
}

pub fn validate_mod_folder(mod_folder: &str) -> Result<String, String> {
    let cleaned = mod_folder.trim();
    let valid_re = Regex::new(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,63}$").expect("valid regex");
    if cleaned.is_empty() || !valid_re.is_match(cleaned) || cleaned.contains("..") {
        return Err(format!(
            "Invalid mod folder name: {mod_folder:?}. Use letters, numbers, spaces, hyphens, or underscores."
        ));
    }
    if is_reserved_mod_name(cleaned) {
        return Err(format!(
            "Mod folder cannot overwrite official Dota 2 directory {cleaned:?}."
        ));
    }
    Ok(cleaned.to_string())
}

pub fn compute_file_hashes(data: &[u8]) -> FileHashes {
    let mut sha1 = Sha1::new();
    sha1.update(data);
    let digest = sha1.finalize();
    let sha1_hex: String = digest.iter().map(|b| format!("{b:02X}")).collect();

    let mut crc = Hasher::new();
    crc.update(data);
    let crc_bytes = crc.finalize().to_le_bytes();
    let crc_hex: String = crc_bytes.iter().map(|b| format!("{b:02X}")).collect();

    FileHashes {
        sha1: sha1_hex,
        crc32: crc_hex,
    }
}

pub fn format_signature_line(data: &[u8]) -> String {
    let hashes = compute_file_hashes(data);
    format!("{SIGNATURE_ENTRY_PREFIX}~SHA1:{};CRC:{}", hashes.sha1, hashes.crc32)
}

pub fn bytes_to_latin1(bytes: &[u8]) -> String {
    bytes.iter().map(|&b| b as char).collect()
}

pub fn latin1_to_bytes(text: &str) -> Vec<u8> {
    text.chars().map(|c| c as u8).collect()
}

fn read_latin1(path: &Path) -> Result<String, String> {
    let bytes = fs::read(path).map_err(|e| e.to_string())?;
    Ok(bytes_to_latin1(&bytes))
}

fn write_atomic(path: &Path, payload: &[u8]) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let tmp_name = format!(
        "{}.tmp",
        path.file_name().and_then(|s| s.to_str()).unwrap_or("file")
    );
    let temporary = path.with_file_name(tmp_name);
    fs::write(&temporary, payload).map_err(|e| e.to_string())?;
    if let Err(err) = fs::rename(&temporary, path) {
        let _ = fs::remove_file(&temporary);
        if fs::write(path, payload).is_err() {
            return Err(err.to_string());
        }
    }
    Ok(())
}

pub fn is_dota_running() -> bool {
    if cfg!(test) {
        return false;
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        if let Ok(out) = Command::new("tasklist")
            .args(["/FI", "IMAGENAME eq dota2.exe", "/NH"])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
        {
            return String::from_utf8_lossy(&out.stdout)
                .to_ascii_lowercase()
                .contains("dota2.exe");
        }
        return false;
    }

    #[cfg(not(windows))]
    {
        for name in ["dota2", "dota2.exe"] {
            if let Ok(out) = Command::new("pgrep").args(["-x", name]).output() {
                if out.status.success() && !String::from_utf8_lossy(&out.stdout).trim().is_empty() {
                    return true;
                }
            }
        }
        false
    }
}

pub fn close_dota_processes() -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        let _ = Command::new("taskkill")
            .args(["/F", "/T", "/IM", "dota2.exe"])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW)
            .status();
    }
    #[cfg(not(windows))]
    {
        for name in ["dota2", "dota2.exe"] {
            let _ = Command::new("pkill")
                .args(["-x", name])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
        }
    }
    !is_dota_running()
}

fn strip_line_comment(line: &str) -> &str {
    let bytes = line.as_bytes();
    let mut in_quotes = false;
    let mut i = 0usize;
    while i < bytes.len() {
        if bytes[i] == b'"' {
            in_quotes = !in_quotes;
        } else if !in_quotes && i + 1 < bytes.len() && &bytes[i..i + 2] == b"//" {
            return &line[..i];
        }
        i += 1;
    }
    line
}

fn find_block(text: &str, keyword: &str, start_at: usize) -> Option<(usize, usize, usize)> {
    let kw_bytes = keyword.as_bytes();
    let bytes = text.as_bytes();
    let mut pos = start_at;

    let is_ident = |b: u8| b.is_ascii_alphanumeric() || b == b'_';

    while pos < bytes.len() {
        // Search for optional `"keyword"` or bare `keyword`
        let mut found_match: Option<(usize, usize)> = None;
        let mut scan = pos;
        while scan < bytes.len() {
            if bytes[scan] == b'"' && scan + 1 + kw_bytes.len() < bytes.len() {
                if &bytes[scan + 1..scan + 1 + kw_bytes.len()] == kw_bytes
                    && bytes[scan + 1 + kw_bytes.len()] == b'"'
                {
                    let prev_ok = scan == 0 || !is_ident(bytes[scan - 1]);
                    let next_idx = scan + 1 + kw_bytes.len() + 1;
                    let next_ok = next_idx >= bytes.len() || !is_ident(bytes[next_idx]);
                    if prev_ok && next_ok {
                        found_match = Some((scan, next_idx));
                        break;
                    }
                }
            }
            if scan + kw_bytes.len() <= bytes.len() && &bytes[scan..scan + kw_bytes.len()] == kw_bytes {
                let prev_ok = scan == 0 || !is_ident(bytes[scan - 1]);
                let next_idx = scan + kw_bytes.len();
                let next_ok = next_idx >= bytes.len() || !is_ident(bytes[next_idx]);
                if prev_ok && next_ok {
                    found_match = Some((scan, next_idx));
                    break;
                }
            }
            scan += 1;
        }

        let Some((kw_idx, match_end)) = found_match else {
            return None;
        };

        let line_start = text[..kw_idx].rfind('\n').map(|i| i + 1).unwrap_or(0);
        let before_kw = &text[line_start..kw_idx];
        if strip_line_comment(before_kw).len() < before_kw.len() {
            match text[kw_idx..].find('\n') {
                Some(nl) => {
                    pos = kw_idx + nl + 1;
                    continue;
                }
                None => return None,
            }
        }

        let mut scan_open = match_end;
        let mut open_idx: Option<usize> = None;
        while scan_open < bytes.len() {
            if scan_open + 1 < bytes.len() && &bytes[scan_open..scan_open + 2] == b"//" {
                match text[scan_open..].find('\n') {
                    Some(nl) => {
                        scan_open += nl + 1;
                        continue;
                    }
                    None => return None,
                }
            }
            if bytes[scan_open] == b'{' {
                open_idx = Some(scan_open);
                break;
            }
            if !bytes[scan_open].is_ascii_whitespace() {
                break;
            }
            scan_open += 1;
        }

        let Some(open_pos) = open_idx else {
            pos = match_end;
            continue;
        };

        let mut depth = 0isize;
        let mut cursor = open_pos;
        let mut in_quotes = false;
        while cursor < bytes.len() {
            let ch = bytes[cursor];
            if ch == b'"' {
                in_quotes = !in_quotes;
            } else if !in_quotes {
                if cursor + 1 < bytes.len() && &bytes[cursor..cursor + 2] == b"//" {
                    match text[cursor..].find('\n') {
                        Some(nl) => {
                            cursor += nl + 1;
                            continue;
                        }
                        None => break,
                    }
                }
                if ch == b'{' {
                    depth += 1;
                } else if ch == b'}' {
                    depth -= 1;
                    if depth == 0 {
                        return Some((kw_idx, open_pos, cursor));
                    }
                }
            }
            cursor += 1;
        }
        return None;
    }
    None
}

pub fn extract_search_paths_block(text: &str) -> Option<&str> {
    let (_, fs_open, fs_close) = find_block(text, "FileSystem", 0)?;
    let (sp_start, _, sp_end) = find_block(text, "SearchPaths", fs_open + 1)?;
    if sp_end > fs_close {
        return None;
    }
    Some(&text[sp_start..=sp_end])
}

fn search_entry_regex() -> Regex {
    Regex::new(r"^(\s*)(Game|Mod)(\s+)([^\s/]+)(.*)$").expect("valid regex")
}

pub fn list_custom_mod_folders(search_paths_block: &str) -> Vec<String> {
    let re = search_entry_regex();
    let mut folders = Vec::new();
    for raw_line in search_paths_block.lines() {
        let uncommented = strip_line_comment(raw_line).trim_end();
        if let Some(caps) = re.captures(uncommented) {
            let target = caps[4].trim_matches('"');
            if !is_official_target(target) && !folders.iter().any(|f| f == target) {
                folders.push(target.to_string());
            }
        }
    }
    folders
}

pub fn detect_mod_folder(dota_directory: &Path) -> String {
    let branch_path = rel_path(dota_directory, BRANCH_GAMEINFO_REL);
    if branch_path.is_file() {
        if let Ok(text) = read_latin1(&branch_path) {
            if let Some(sp) = extract_search_paths_block(&text) {
                let custom = list_custom_mod_folders(sp);
                if let Some(first) = custom.into_iter().next() {
                    return first;
                }
            }
        }
    }
    for candidate in KNOWN_MOD_FOLDERS {
        if dota_directory
            .join("game")
            .join(candidate)
            .join("pak01_dir.vpk")
            .is_file()
        {
            return candidate.to_string();
        }
    }
    for candidate in KNOWN_MOD_FOLDERS {
        if dota_directory.join("game").join(candidate).is_dir() {
            return candidate.to_string();
        }
    }
    DEFAULT_MOD_FOLDER.to_string()
}

pub fn clean_gameinfo_gi(gameinfo_text: &str) -> Result<(String, bool), String> {
    let (_, fs_open, fs_close) = find_block(gameinfo_text, "FileSystem", 0)
        .ok_or_else(|| "gameinfo.gi does not contain a valid FileSystem block.".to_string())?;
    let (sp_start, _, sp_end) = find_block(gameinfo_text, "SearchPaths", fs_open + 1)
        .filter(|(_, _, end)| *end <= fs_close)
        .ok_or_else(|| "gameinfo.gi does not contain a valid SearchPaths block.".to_string())?;

    let re = search_entry_regex();
    let comment_re = Regex::new(r"\s*//.*$").expect("valid regex");
    let sp_slice = &gameinfo_text[sp_start..=sp_end];
    let mut kept_lines = Vec::new();
    let mut changed = false;

    for line in sp_slice.split_inclusive('\n') {
        let ending = if line.ends_with("\r\n") {
            "\r\n"
        } else if line.ends_with('\n') {
            "\n"
        } else {
            ""
        };
        let mut body = line[..line.len() - ending.len()].to_string();
        let uncommented = strip_line_comment(&body).trim_end().to_string();
        if let Some(caps) = re.captures(&uncommented) {
            let target = caps[4].trim_matches('"');
            if !is_official_target(target) {
                changed = true;
                continue;
            }
        }
        if FOREIGN_MARKERS.iter().any(|m| body.contains(m)) && body.contains("SearchPaths") {
            body = comment_re.replace(&body, "").into_owned();
            changed = true;
        }
        kept_lines.push(format!("{body}{ending}"));
    }

    if !changed {
        return Ok((gameinfo_text.to_string(), false));
    }
    let rebuilt = format!(
        "{}{}{}",
        &gameinfo_text[..sp_start],
        kept_lines.concat(),
        &gameinfo_text[sp_end + 1..]
    );
    Ok((rebuilt, true))
}

pub fn vanilla_branch_hashes(signatures_text: &str) -> Option<FileHashes> {
    let branch_re =
        Regex::new(r"gameinfo_branchspecific\.gi~SHA1:([0-9A-Fa-f]{40});CRC:([0-9A-Fa-f]{8})\s*$")
            .expect("valid regex");
    let lines: Vec<&str> = signatures_text.lines().collect();
    let digest_idx = lines
        .iter()
        .position(|l| l.starts_with("DIGEST:"))
        .unwrap_or(lines.len());
    for line in &lines[..digest_idx] {
        if let Some(caps) = branch_re.captures(line) {
            return Some(FileHashes {
                sha1: caps[1].to_ascii_uppercase(),
                crc32: caps[2].to_ascii_uppercase(),
            });
        }
    }
    None
}

pub fn strip_signature_overrides(signatures_text: &str) -> String {
    let eol = if signatures_text.contains("\r\n") { "\r\n" } else { "\n" };
    let trailing_newline = signatures_text.ends_with("\r\n") || signatures_text.ends_with('\n');
    let lines: Vec<&str> = signatures_text.lines().collect();
    let digest_idx = lines.iter().position(|l| l.starts_with("DIGEST:"));

    let kept: Vec<&str> = if let Some(idx) = digest_idx {
        lines[..=idx].to_vec()
    } else {
        let prefix = format!("{SIGNATURE_ENTRY_PREFIX}~");
        let mut seen_branch = false;
        let mut out = Vec::new();
        for line in lines {
            if line.starts_with(&prefix) {
                if seen_branch {
                    continue;
                }
                seen_branch = true;
            }
            out.push(line);
        }
        while out.last().is_some_and(|l| l.trim().is_empty()) {
            out.pop();
        }
        out
    };

    let mut result = kept.join(eol);
    if trailing_newline || digest_idx.is_some() {
        result.push_str(eol);
    }
    result
}

pub fn has_signature_override(signatures_text: &str, expected_line: Option<&str>) -> bool {
    let lines: Vec<&str> = signatures_text.lines().collect();
    let digest_idx = lines.iter().position(|l| l.starts_with("DIGEST:"));
    let tail = if let Some(idx) = digest_idx {
        &lines[idx + 1..]
    } else if !lines.is_empty() {
        &lines[1..]
    } else {
        &[]
    };
    let prefix = format!("{SIGNATURE_ENTRY_PREFIX}~");
    for line in tail {
        let stripped = line.trim();
        if !stripped.starts_with(&prefix) {
            continue;
        }
        if expected_line.is_none_or(|exp| stripped == exp) {
            return true;
        }
    }
    false
}

pub fn strip_branch_search_paths(
    branch_text: &str,
    target_hashes: Option<&FileHashes>,
) -> Result<(String, bool), String> {
    if let Some(want) = target_hashes {
        if &compute_file_hashes(&latin1_to_bytes(branch_text)) == want {
            return Ok((branch_text.to_string(), true));
        }
    }

    let eol = if branch_text.contains("\r\n") { "\r\n" } else { "\n" };
    let mut working = branch_text.to_string();

    for _ in 0..8 {
        let (_, fs_open, fs_close) = find_block(&working, "FileSystem", 0)
            .ok_or_else(|| "gameinfo_branchspecific.gi does not contain a FileSystem block.".to_string())?;
        let Some((sp_start, _, sp_end)) = find_block(&working, "SearchPaths", fs_open + 1) else {
            break;
        };
        if sp_end > fs_close {
            break;
        }

        let bytes = working.as_bytes();
        let mut trim_left = sp_start;
        while trim_left > fs_open + 1 && matches!(bytes[trim_left - 1], b' ' | b'\t' | b'\r' | b'\n') {
            trim_left -= 1;
        }
        let mut trim_right = sp_end + 1;
        while trim_right < fs_close && matches!(bytes[trim_right], b' ' | b'\t') {
            trim_right += 1;
        }
        if trim_right + 1 < bytes.len() && &bytes[trim_right..trim_right + 2] == b"//" {
            trim_right = working[trim_right..]
                .find('\n')
                .map(|n| trim_right + n + 1)
                .unwrap_or(fs_close);
        }
        while trim_right < fs_close && matches!(working.as_bytes()[trim_right], b' ' | b'\t' | b'\r' | b'\n') {
            trim_right += 1;
        }

        let joiner = if working[trim_right..].starts_with('}') {
            format!("{eol}\t")
        } else {
            format!("{eol}\t\t")
        };
        working = format!("{}{joiner}{}", &working[..trim_left], &working[trim_right..]);
    }

    let Some(want) = target_hashes else {
        return Ok((working, false));
    };

    if &compute_file_hashes(&latin1_to_bytes(&working)) == want {
        return Ok((working, true));
    }

    if let Some((_, _, fs_close)) = find_block(&working, "FileSystem", 0) {
        if let Some(line_start) = working[..fs_close].rfind('\n') {
            let head = working[..line_start].trim_end_matches('\r');
            let tail = &working[fs_close..];
            for candidate_eol in ["\r\n", "\n"] {
                for indent in ["\t", "", "\t\t", "    "] {
                    let rebuilt = format!("{head}{candidate_eol}{indent}{tail}");
                    let norm = rebuilt.replace("\r\n", "\n").replace('\n', candidate_eol);
                    for variant in [&rebuilt, &norm] {
                        for trailing in ["", candidate_eol] {
                            let attempt = format!(
                                "{}{trailing}",
                                variant.trim_end_matches(&['\r', '\n'][..])
                            );
                            if &compute_file_hashes(&latin1_to_bytes(&attempt)) == want {
                                return Ok((attempt, true));
                            }
                        }
                    }
                }
            }
        }
    }

    let matched = &compute_file_hashes(&latin1_to_bytes(&working)) == want;
    Ok((working, matched))
}

fn normalize_search_path_entries(search_paths_block: &str) -> Vec<(String, String)> {
    let mut entries = Vec::new();
    for raw_line in search_paths_block.lines() {
        let clean = strip_line_comment(raw_line).trim();
        if clean.is_empty() || clean == "SearchPaths" || clean == "{" || clean == "}" {
            continue;
        }
        let mut parts = clean.splitn(2, char::is_whitespace);
        if let (Some(k), Some(v)) = (parts.next(), parts.next()) {
            let v_trimmed = v.trim();
            if !v_trimmed.is_empty() {
                entries.push((k.to_string(), v_trimmed.to_string()));
            }
        }
    }
    entries
}

pub fn inject_mod_into_search_paths(search_paths_block: &str, mod_folder: &str) -> Result<String, String> {
    let mod_folder = validate_mod_folder(mod_folder)?;
    let eol = if search_paths_block.contains("\r\n") { "\r\n" } else { "\n" };
    let re = search_entry_regex();
    let mut out_lines = Vec::new();
    let mut added_game = false;
    let mut added_mod = false;

    for raw_line in search_paths_block.lines() {
        let stripped = raw_line.trim();
        let uncommented = strip_line_comment(raw_line).trim_end();

        if stripped.starts_with("SearchPaths") {
            out_lines.push(format!("SearchPaths // {PATCH_MARKER}"));
            continue;
        }

        if let Some(caps) = re.captures(uncommented) {
            let indent = &caps[1];
            let key = &caps[2];
            let spacing = &caps[3];
            let target_clean = caps[4].trim_matches('"');
            if !is_official_target(target_clean) {
                continue;
            }
            if key == "Game" && target_clean == "dota" && !added_game {
                out_lines.push(format!("{indent}Game{spacing}{mod_folder}"));
                added_game = true;
            } else if key == "Mod" && target_clean == "dota" && !added_mod {
                out_lines.push(format!("{indent}Mod{spacing}{mod_folder}"));
                added_mod = true;
            }
        }
        out_lines.push(raw_line.to_string());
    }

    if !added_game || !added_mod {
        return Err("Could not locate 'Game dota' and 'Mod dota' entries in gameinfo.gi.".to_string());
    }
    Ok(out_lines.join(eol))
}

pub fn build_patched_branch(
    clean_branch_text: &str,
    clean_gameinfo_text: &str,
    mod_folder: &str,
) -> Result<String, String> {
    let mod_folder = validate_mod_folder(mod_folder)?;
    let base_sp = extract_search_paths_block(clean_gameinfo_text)
        .ok_or_else(|| "SearchPaths block missing from gameinfo.gi.".to_string())?;
    let patched_sp = inject_mod_into_search_paths(base_sp, &mod_folder)?;

    let (_, _, fs_close) = find_block(clean_branch_text, "FileSystem", 0)
        .ok_or_else(|| "FileSystem block missing from gameinfo_branchspecific.gi.".to_string())?;

    let eol = if clean_branch_text.contains("\r\n") { "\r\n" } else { "\n" };
    let head = clean_branch_text[..fs_close].trim_end_matches(&[' ', '\t', '\r', '\n'][..]);
    let mut indented_lines = Vec::new();
    for line in patched_sp.lines() {
        let stripped = line.trim();
        if stripped.is_empty() {
            indented_lines.push(String::new());
        } else if stripped.starts_with("SearchPaths") || stripped.starts_with('{') || stripped.starts_with('}') {
            indented_lines.push(format!("\t\t{stripped}"));
        } else {
            indented_lines.push(format!("\t\t\t{stripped}"));
        }
    }
    let spliced = indented_lines.join(eol);
    Ok(format!("{head}{eol}{eol}{spliced}{eol}\t{}", &clean_branch_text[fs_close..]))
}

fn resolve_clean_branch(
    branch_path: &Path,
    current_branch_text: &str,
    want_hashes: Option<&FileHashes>,
) -> Result<(String, bool), String> {
    let candidates = [
        branch_path.with_file_name(format!(
            "{}.orig",
            branch_path.file_name().unwrap().to_string_lossy()
        )),
        branch_path.with_extension("gi_backup"),
        branch_path.with_file_name(format!(
            "{}.bak",
            branch_path.file_name().unwrap().to_string_lossy()
        )),
    ];

    for backup in candidates {
        if !backup.is_file() {
            continue;
        }
        let Ok(backup_text) = read_latin1(&backup) else {
            continue;
        };
        if let Ok((cleaned_backup, verified)) = strip_branch_search_paths(&backup_text, want_hashes) {
            if want_hashes.is_some() && verified {
                return Ok((cleaned_backup, true));
            }
            if want_hashes.is_none() && extract_search_paths_block(&cleaned_backup).is_none() {
                return Ok((cleaned_backup, false));
            }
        }
    }

    strip_branch_search_paths(current_branch_text, want_hashes)
}

pub fn inspect_matchmaking_state(
    dota_directory: &Path,
    mod_folder: Option<&str>,
) -> Result<MatchmakingStatus, String> {
    let resolved_folder = match mod_folder {
        Some(f) => validate_mod_folder(f)?,
        None => detect_mod_folder(dota_directory),
    };
    let mod_vpk_path = dota_directory
        .join("game")
        .join(&resolved_folder)
        .join("pak01_dir.vpk");
    let running = is_dota_running();

    let branch_path = rel_path(dota_directory, BRANCH_GAMEINFO_REL);
    let gameinfo_path = rel_path(dota_directory, GAMEINFO_REL);
    let sig_path = find_signatures_path(dota_directory);

    let branch_exists = branch_path.is_file();
    let gameinfo_exists = gameinfo_path.is_file();
    let signatures_exists = sig_path.is_file();

    if !is_dota_directory(dota_directory) || !branch_exists || !gameinfo_exists {
        return Ok(MatchmakingStatus {
            dota_directory: dota_directory.to_path_buf(),
            mod_folder: resolved_folder,
            mod_vpk_exists: mod_vpk_path.is_file(),
            mod_vpk_path,
            dota_running: running,
            branch_exists,
            gameinfo_exists,
            signatures_exists,
            branch_patched: false,
            active_mod_folders: Vec::new(),
            gameinfo_polluted: false,
            signatures_valid: false,
            search_paths_current: false,
            vanilla_verified: false,
            healthy_for_matchmaking: false,
            state_code: "missing_files".to_string(),
            summary: "Select a valid Dota 2 directory containing gameinfo.gi and gameinfo_branchspecific.gi.".to_string(),
        });
    }

    let branch_bytes = fs::read(&branch_path).map_err(|e| e.to_string())?;
    let branch_text = bytes_to_latin1(&branch_bytes);
    let gameinfo_text = read_latin1(&gameinfo_path)?;
    let (clean_gi, gi_polluted) = clean_gameinfo_gi(&gameinfo_text)?;

    let sig_text = if signatures_exists {
        read_latin1(&sig_path)?
    } else {
        String::new()
    };
    let want_vanilla = if signatures_exists {
        vanilla_branch_hashes(&sig_text)
    } else {
        None
    };

    let branch_sp = extract_search_paths_block(&branch_text);
    let branch_patched = branch_sp.is_some();
    let active_folders = branch_sp.map(list_custom_mod_folders).unwrap_or_default();

    let mut search_paths_current = false;
    if let Some(bsp) = branch_sp {
        if let Some(gi_sp) = extract_search_paths_block(&clean_gi) {
            if let Ok(expected_sp) = inject_mod_into_search_paths(gi_sp, &resolved_folder) {
                search_paths_current =
                    normalize_search_path_entries(bsp) == normalize_search_path_entries(&expected_sp);
            }
        }
    }

    let (signatures_valid, vanilla_verified) = if signatures_exists {
        if branch_patched {
            let expected_sig = format_signature_line(&branch_bytes);
            let sig_ok = has_signature_override(&sig_text, Some(&expected_sig));
            let (_, van_ok) =
                resolve_clean_branch(&branch_path, &branch_text, want_vanilla.as_ref())?;
            (sig_ok, van_ok)
        } else {
            let has_stale = has_signature_override(&sig_text, None);
            let van_ok = want_vanilla
                .as_ref()
                .is_none_or(|w| &compute_file_hashes(&branch_bytes) == w);
            (van_ok && !has_stale, van_ok)
        }
    } else {
        (true, true)
    };

    let (healthy, code, summary) = if gi_polluted {
        (
            false,
            "broken_gameinfo_polluted",
            "gameinfo.gi has direct mod edits that block matchmaking. Run Fix Matchmaking.".to_string(),
        )
    } else if branch_patched {
        if !signatures_valid {
            (
                false,
                "broken_unsigned",
                "Mod SearchPaths are active, but dota.signatures does not match this Dota 2 patch.".to_string(),
            )
        } else if !search_paths_current {
            let list = if active_folders.is_empty() {
                "none".to_string()
            } else {
                active_folders.join(", ")
            };
            (
                false,
                "broken_stale_paths",
                format!("Mounted SearchPaths ({list}) are out of sync with gameinfo.gi."),
            )
        } else {
            let vpk_note = if mod_vpk_path.is_file() {
                "pak01_dir.vpk ready"
            } else {
                "awaiting pak01_dir.vpk"
            };
            (
                true,
                "ready_modded",
                format!("Matchmaking ready · Mod: {resolved_folder} ({vpk_note})."),
            )
        }
    } else if !signatures_valid || !vanilla_verified {
        (
            false,
            "broken_corrupt_branch",
            "Configuration hash mismatch after update. Run Fix Matchmaking or Restore Vanilla.".to_string(),
        )
    } else {
        (
            true,
            "ready_vanilla",
            "Vanilla configuration active. Run Fix Matchmaking to mount mods safely.".to_string(),
        )
    };

    Ok(MatchmakingStatus {
        dota_directory: dota_directory.to_path_buf(),
        mod_folder: resolved_folder,
        mod_vpk_exists: mod_vpk_path.is_file(),
        mod_vpk_path,
        dota_running: running,
        branch_exists,
        gameinfo_exists,
        signatures_exists,
        branch_patched,
        active_mod_folders: active_folders,
        gameinfo_polluted: gi_polluted,
        signatures_valid,
        search_paths_current,
        vanilla_verified,
        healthy_for_matchmaking: healthy,
        state_code: code.to_string(),
        summary,
    })
}

pub fn fix_matchmaking<F>(
    dota_directory: &Path,
    mod_folder: &str,
    create_backup: bool,
    force_close_dota: bool,
    mut log: F,
) -> Result<MatchmakingResult, String>
where
    F: FnMut(&str),
{
    let mod_folder = validate_mod_folder(mod_folder)?;
    if !is_dota_directory(dota_directory) {
        return Err(format!(
            "Valid Dota 2 installation not found at: {}",
            dota_directory.display()
        ));
    }

    let branch_path = rel_path(dota_directory, BRANCH_GAMEINFO_REL);
    let gameinfo_path = rel_path(dota_directory, GAMEINFO_REL);
    let sig_path = find_signatures_path(dota_directory);

    if !gameinfo_path.is_file() {
        return Err(format!("Missing required file: {}", gameinfo_path.display()));
    }
    if !branch_path.is_file() {
        return Err(format!("Missing required file: {}", branch_path.display()));
    }

    log("[1/4] Checking Dota 2 process and installation state...");
    if is_dota_running() {
        if force_close_dota {
            log("  Closing running Dota 2 client...");
            if !close_dota_processes() {
                return Err("Could not close Dota 2. Close it manually and retry.".to_string());
            }
        } else {
            return Err("Dota 2 is currently running. Close Dota 2 before repairing matchmaking.".to_string());
        }
    }

    log("[2/4] Cleaning configuration templates and refreshing build-verified backups...");
    let raw_gameinfo = read_latin1(&gameinfo_path)?;
    let (clean_gi, gi_was_polluted) = clean_gameinfo_gi(&raw_gameinfo)?;
    if gi_was_polluted {
        write_atomic(&gameinfo_path, &latin1_to_bytes(&clean_gi))?;
        log("  Cleaned direct mod entries from game/dota/gameinfo.gi");
    }

    let signatures_present = sig_path.is_file();
    let mut clean_sig_text = String::new();
    let mut want_vanilla: Option<FileHashes> = None;
    if signatures_present {
        let raw_sig = read_latin1(&sig_path)?;
        clean_sig_text = strip_signature_overrides(&raw_sig);
        want_vanilla = vanilla_branch_hashes(&clean_sig_text);
    }

    let raw_branch = read_latin1(&branch_path)?;
    let (clean_branch, verified_vanilla) =
        resolve_clean_branch(&branch_path, &raw_branch, want_vanilla.as_ref())?;
    if let (Some(want), true) = (&want_vanilla, verified_vanilla) {
        log(&format!("  Verified vanilla branch baseline (SHA1: {}...)", &want.sha1[..12]));
    } else {
        log("  Reconstructed clean gameinfo_branchspecific.gi baseline");
    }

    let mut backups_updated = Vec::new();
    if create_backup {
        let branch_orig = branch_path.with_file_name(format!(
            "{}.orig",
            branch_path.file_name().unwrap().to_string_lossy()
        ));
        write_atomic(&branch_orig, &latin1_to_bytes(&clean_branch))?;
        backups_updated.push(branch_orig);

        if signatures_present {
            let sig_orig = sig_path.with_file_name(format!(
                "{}.orig",
                sig_path.file_name().unwrap().to_string_lossy()
            ));
            write_atomic(&sig_orig, &latin1_to_bytes(&clean_sig_text))?;
            backups_updated.push(sig_orig);
        }
        log(&format!("  Saved current-build backups ({} files)", backups_updated.len()));
    }

    let stale_gi = branch_path.with_extension("gi_backup");
    if stale_gi.is_file() {
        let _ = fs::remove_file(&stale_gi);
        log(&format!("  Removed legacy stale backup: {}", stale_gi.file_name().unwrap().to_string_lossy()));
    }
    if signatures_present {
        let stale_sig = sig_path.with_extension("signatures_backup");
        if stale_sig.is_file() {
            let _ = fs::remove_file(&stale_sig);
            log(&format!("  Removed legacy stale backup: {}", stale_sig.file_name().unwrap().to_string_lossy()));
        }
    }

    log(&format!(
        "[3/4] Mounting '{mod_folder}' SearchPaths in gameinfo_branchspecific.gi..."
    ));
    let patched_branch_text = build_patched_branch(&clean_branch, &clean_gi, &mod_folder)?;
    let patched_branch_bytes = latin1_to_bytes(&patched_branch_text);
    write_atomic(&branch_path, &patched_branch_bytes)?;

    let mod_dir = dota_directory.join("game").join(&mod_folder);
    fs::create_dir_all(&mod_dir).map_err(|e| e.to_string())?;
    log(&format!("  Ensured mod directory: {}", mod_dir.display()));

    let branch_hashes = compute_file_hashes(&patched_branch_bytes);
    log("[4/4] Updating dota.signatures integrity digest...");
    if signatures_present {
        let sig_eol = if clean_sig_text.contains("\r\n") { "\r\n" } else { "\n" };
        let sig_line = format_signature_line(&patched_branch_bytes);
        let signed_text = format!(
            "{}{sig_eol}{sig_line}{sig_eol}",
            clean_sig_text.trim_end_matches(&['\r', '\n'][..])
        );
        write_atomic(&sig_path, &latin1_to_bytes(&signed_text))?;
        log(&format!("  Signed SHA1:{} | CRC:{}", branch_hashes.sha1, branch_hashes.crc32));
    } else {
        log("  No dota.signatures required on this platform build");
    }

    let status = inspect_matchmaking_state(dota_directory, Some(&mod_folder))?;
    log("DONE! Matchmaking repaired and mod search paths signed.");

    Ok(MatchmakingResult {
        action: "fix".to_string(),
        dota_directory: dota_directory.to_path_buf(),
        mod_folder,
        branch_path,
        gameinfo_path,
        signatures_path: if signatures_present { Some(sig_path) } else { None },
        mod_directory: Some(mod_dir),
        backups_updated,
        branch_hashes,
        status,
    })
}

pub fn restore_vanilla_matchmaking<F>(
    dota_directory: &Path,
    mod_folder: Option<&str>,
    force_close_dota: bool,
    mut log: F,
) -> Result<MatchmakingResult, String>
where
    F: FnMut(&str),
{
    let resolved_folder = match mod_folder {
        Some(f) => validate_mod_folder(f)?,
        None => detect_mod_folder(dota_directory),
    };
    if !is_dota_directory(dota_directory) {
        return Err(format!(
            "Valid Dota 2 installation not found at: {}",
            dota_directory.display()
        ));
    }

    let branch_path = rel_path(dota_directory, BRANCH_GAMEINFO_REL);
    let gameinfo_path = rel_path(dota_directory, GAMEINFO_REL);
    let sig_path = find_signatures_path(dota_directory);

    if !gameinfo_path.is_file() {
        return Err(format!("Missing required file: {}", gameinfo_path.display()));
    }
    if !branch_path.is_file() {
        return Err(format!("Missing required file: {}", branch_path.display()));
    }

    log("[1/3] Checking Dota 2 process state...");
    if is_dota_running() {
        if force_close_dota {
            log("  Closing running Dota 2 client...");
            if !close_dota_processes() {
                return Err("Could not close Dota 2. Close it manually and retry.".to_string());
            }
        } else {
            return Err("Dota 2 is currently running. Close Dota 2 before restoring vanilla files.".to_string());
        }
    }

    log("[2/3] Restoring official dota.signatures list...");
    let signatures_present = sig_path.is_file();
    let mut want_vanilla: Option<FileHashes> = None;
    if signatures_present {
        let clean_sig = strip_signature_overrides(&read_latin1(&sig_path)?);
        want_vanilla = vanilla_branch_hashes(&clean_sig);
        write_atomic(&sig_path, &latin1_to_bytes(&clean_sig))?;
        log("  Removed custom post-DIGEST signature entries");
    } else {
        log("  No dota.signatures file present on this platform");
    }

    log("[3/3] Restoring vanilla gameinfo_branchspecific.gi and gameinfo.gi...");
    let (clean_gi, gi_was_polluted) = clean_gameinfo_gi(&read_latin1(&gameinfo_path)?)?;
    if gi_was_polluted {
        write_atomic(&gameinfo_path, &latin1_to_bytes(&clean_gi))?;
        log("  Removed foreign mod lines from gameinfo.gi");
    }

    let raw_branch = read_latin1(&branch_path)?;
    let (clean_branch, verified) =
        resolve_clean_branch(&branch_path, &raw_branch, want_vanilla.as_ref())?;
    let clean_branch_bytes = latin1_to_bytes(&clean_branch);
    write_atomic(&branch_path, &clean_branch_bytes)?;

    let branch_hashes = compute_file_hashes(&clean_branch_bytes);
    if want_vanilla.is_some() && verified {
        log(&format!("  Verified exact Valve SHA1:{} | CRC:{}", branch_hashes.sha1, branch_hashes.crc32));
    } else {
        log(&format!(
            "  Restored unpatched gameinfo_branchspecific.gi (SHA1:{}...)",
            &branch_hashes.sha1[..12]
        ));
    }

    let _ = fs::remove_file(branch_path.with_extension("gi_backup"));
    if signatures_present {
        let _ = fs::remove_file(sig_path.with_extension("signatures_backup"));
    }

    let status = inspect_matchmaking_state(dota_directory, Some(&resolved_folder))?;
    log("DONE! Vanilla matchmaking configuration restored.");

    Ok(MatchmakingResult {
        action: "restore".to_string(),
        dota_directory: dota_directory.to_path_buf(),
        mod_folder: resolved_folder,
        branch_path,
        gameinfo_path,
        signatures_path: if signatures_present { Some(sig_path) } else { None },
        mod_directory: None,
        backups_updated: Vec::new(),
        branch_hashes,
        status,
    })
}

#[allow(dead_code)]
fn _unused() {
    let _ = HashSet::<String>::new;
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::paths::{ORIGINAL_VPK_REL, WIN64_SIGNATURES_REL};
    use crate::vpk::build_vpk;
    use tempfile::TempDir;

    const VANILLA_GAMEINFO_V1: &str = "\"GameInfo\"\r\n{\r\n\tFileSystem\r\n\t{\r\n\t\tSearchPaths\r\n\t\t{\r\n\t\t\tGame_Language\t\tdota_*LANGUAGE*\r\n\t\t\tGame_LowViolence\tdota_lv\r\n\t\t\tGame\t\t\t\tdota\r\n\t\t\tGame\t\t\t\tcore\r\n\t\t\tMod\t\t\t\t\tdota\r\n\t\t\tWrite\t\t\t\tdota\r\n\t\t\tAddonRoot\t\t\tdota_addons\r\n\t\t\tPublicContent\t\tdota_core\r\n\t\t\tPublicContent\t\tcore\r\n\t\t}\r\n\t}\r\n}\r\n";

    const VANILLA_GAMEINFO_V2: &str = "\"GameInfo\"\r\n{\r\n\tFileSystem\r\n\t{\r\n\t\tSearchPaths\r\n\t\t{\r\n\t\t\tGame_AudioLanguage\tdota_*LANGUAGE*\r\n\t\t\tGame_LowViolence\tdota_lv\r\n\t\t\tGame\t\t\t\tdota\r\n\t\t\tGame\t\t\t\tcore\r\n\t\t\tMod\t\t\t\t\tdota\r\n\t\t\tWrite\t\t\t\tdota\r\n\t\t\tAddonRoot_AudioLanguage\tdota_*LANGUAGE*_addons\r\n\t\t\tAddonRoot\t\t\tdota_addons\r\n\t\t\tPublicContent\t\tdota_core\r\n\t\t\tPublicContent\t\tcore\r\n\t\t}\r\n\t}\r\n}\r\n";

    const VANILLA_BRANCH: &str = "\"GameInfo\"\r\n{\r\n\tgame\t\t\"Dota 2\"\r\n\ttitle\t\t\"Dota 2\"\r\n\r\n\tFileSystem\r\n\t{\r\n\t\tSteamAppId\t\t\t\t570\r\n\t}\r\n}\r\n";

    fn make_signatures(branch_bytes: &[u8], exe_sha1: &str) -> String {
        let branch_line = format_signature_line(branch_bytes);
        format!(
            "{branch_line}\r\n...\\..\\..\\bin\\win64\\dota2.exe~SHA1:{exe_sha1};CRC:12345678\r\nDIGEST:DEADBEEF\r\n"
        )
    }

    fn create_mock_dota(root: &Path, gameinfo: &str, exe_sha1: &str) -> PathBuf {
        let dota = root.join("dota 2 beta");
        let vpk = rel_path(&dota, ORIGINAL_VPK_REL);
        fs::create_dir_all(vpk.parent().unwrap()).unwrap();
        build_vpk([("scripts/items/items_game.txt", b"\"items_game\" {}".as_slice())], &vpk).unwrap();

        fs::write(rel_path(&dota, GAMEINFO_REL), gameinfo.as_bytes()).unwrap();
        fs::write(rel_path(&dota, BRANCH_GAMEINFO_REL), VANILLA_BRANCH.as_bytes()).unwrap();

        let sig = rel_path(&dota, WIN64_SIGNATURES_REL);
        fs::create_dir_all(sig.parent().unwrap()).unwrap();
        fs::write(&sig, make_signatures(VANILLA_BRANCH.as_bytes(), exe_sha1).as_bytes()).unwrap();
        dota
    }

    #[test]
    fn little_endian_crc_and_sha1_format() {
        let hashes = compute_file_hashes(b"123456789");
        assert_eq!(hashes.sha1, "F7C3BC1D808E04732ADF679965CCC34CA7AE3441");
        assert_eq!(hashes.crc32, "2639F4CB");
    }

    #[test]
    fn fix_and_restore_roundtrip_matches_vanilla() {
        let tmp = TempDir::new().unwrap();
        let dota = create_mock_dota(tmp.path(), VANILLA_GAMEINFO_V2, &"A".repeat(40));

        let initial = inspect_matchmaking_state(&dota, None).unwrap();
        assert!(initial.healthy_for_matchmaking);
        assert_eq!(initial.state_code, "ready_vanilla");

        let fixed = fix_matchmaking(&dota, DEFAULT_MOD_FOLDER, true, false, |_| {}).unwrap();
        assert!(fixed.status.healthy_for_matchmaking);
        assert_eq!(fixed.status.state_code, "ready_modded");
        assert!(fixed.status.branch_patched);
        assert!(fixed.status.signatures_valid);
        assert!(fixed.status.search_paths_current);
        assert_eq!(fixed.status.active_mod_folders, vec![DEFAULT_MOD_FOLDER]);

        let sig_path = find_signatures_path(&dota);
        let sig_lines: Vec<String> = fs::read_to_string(&sig_path)
            .unwrap()
            .lines()
            .map(str::to_string)
            .collect();
        let branch_bytes = fs::read(rel_path(&dota, BRANCH_GAMEINFO_REL)).unwrap();
        assert_eq!(sig_lines.last().unwrap(), &format_signature_line(&branch_bytes));

        let restored = restore_vanilla_matchmaking(&dota, None, false, |_| {}).unwrap();
        assert!(restored.status.healthy_for_matchmaking);
        assert_eq!(restored.status.state_code, "ready_vanilla");
        assert!(restored.status.vanilla_verified);
        assert_eq!(
            fs::read(rel_path(&dota, BRANCH_GAMEINFO_REL)).unwrap(),
            VANILLA_BRANCH.as_bytes()
        );
    }

    #[test]
    fn post_patch_update_preserves_new_sigs_and_cleans_stale_backups() {
        let tmp = TempDir::new().unwrap();
        let dota = create_mock_dota(tmp.path(), VANILLA_GAMEINFO_V1, &"0".repeat(40));
        fix_matchmaking(&dota, DEFAULT_MOD_FOLDER, true, false, |_| {}).unwrap();

        let stale_backup = rel_path(&dota, BRANCH_GAMEINFO_REL).with_extension("gi_backup");
        fs::write(&stale_backup, VANILLA_BRANCH.replace("570", "999")).unwrap();

        let new_exe = "B".repeat(40);
        let sig_path = find_signatures_path(&dota);
        fs::write(
            &sig_path,
            make_signatures(VANILLA_BRANCH.as_bytes(), &new_exe).as_bytes(),
        )
        .unwrap();
        fs::write(rel_path(&dota, GAMEINFO_REL), VANILLA_GAMEINFO_V2.as_bytes()).unwrap();

        let broken = inspect_matchmaking_state(&dota, None).unwrap();
        assert!(!broken.healthy_for_matchmaking);
        assert_eq!(broken.state_code, "broken_unsigned");

        let repaired = fix_matchmaking(&dota, DEFAULT_MOD_FOLDER, true, false, |_| {}).unwrap();
        assert!(repaired.status.healthy_for_matchmaking);
        assert_eq!(repaired.status.state_code, "ready_modded");
        assert!(!stale_backup.exists());

        let updated_sig = fs::read_to_string(&sig_path).unwrap();
        assert!(updated_sig.contains(&new_exe));
        assert!(!updated_sig.contains(&"0".repeat(40)));
        let updated_branch = fs::read_to_string(rel_path(&dota, BRANCH_GAMEINFO_REL)).unwrap();
        assert!(updated_branch.contains("Game_AudioLanguage"));
    }

    #[test]
    fn polluted_gameinfo_gi_is_cleaned_automatically() {
        let tmp = TempDir::new().unwrap();
        let polluted = VANILLA_GAMEINFO_V2.replace(
            "\t\t\tGame\t\t\t\tdota\r\n",
            "\t\t\tGame\t\t\t\tDotaModdingCommunityMods\r\n\t\t\tGame\t\t\t\tdota\r\n",
        );
        let dota = create_mock_dota(tmp.path(), &polluted, &"A".repeat(40));

        let state = inspect_matchmaking_state(&dota, None).unwrap();
        assert!(!state.healthy_for_matchmaking);
        assert_eq!(state.state_code, "broken_gameinfo_polluted");

        let repaired = fix_matchmaking(&dota, DEFAULT_MOD_FOLDER, true, false, |_| {}).unwrap();
        assert!(repaired.status.healthy_for_matchmaking);
        let cleaned = fs::read_to_string(rel_path(&dota, GAMEINFO_REL)).unwrap();
        assert!(!cleaned.contains("DotaModdingCommunityMods"));
    }

    #[test]
    fn rejects_invalid_mod_folders() {
        for invalid in ["", "../escape", "dota", "core", "a/b", r"a\b"] {
            assert!(validate_mod_folder(invalid).is_err());
        }
    }
}
