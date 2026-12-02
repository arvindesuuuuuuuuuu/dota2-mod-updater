use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{self, BufReader, BufWriter, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

use crc32fast::Hasher;
use regex::Regex;

pub const VPK_SIGNATURE: u32 = 0x55AA_1234;
pub const EMBEDDED_ARCHIVE: u16 = 0x7FFF;
const CHUNK_SIZE: usize = 4 * 1024 * 1024;

#[allow(dead_code)]
#[derive(Debug, Clone)]
pub struct VpkEntry {
    pub path: String,
    pub crc32: u32,
    pub preload: Vec<u8>,
    pub archive_index: u16,
    pub offset: u32,
    pub length: u32,
}

#[allow(dead_code)]
#[derive(Debug, Clone)]
pub struct VpkArchive {
    pub path: PathBuf,
    pub version: u32,
    pub entries: BTreeMap<String, VpkEntry>,
    data_offset: u64,
}

pub fn resolve_vpk_directory_path(path: &Path) -> Result<PathBuf, String> {
    let Some(name) = path.file_name().and_then(|n| n.to_str()) else {
        return Ok(path.to_path_buf());
    };
    let re = Regex::new(r"(?i)^(?P<prefix>.+)_\d{3}\.vpk$").expect("valid regex");
    let Some(caps) = re.captures(name) else {
        return Ok(path.to_path_buf());
    };
    let dir_name = format!("{}_dir.vpk", &caps["prefix"]);
    let directory_archive = path.with_file_name(&dir_name);
    if directory_archive.is_file() {
        return Ok(directory_archive);
    }
    if path.is_file() {
        return Err(format!(
            "{name} is a VPK data part, not an archive index. Its matching directory archive was not found: {dir_name}"
        ));
    }
    Ok(path.to_path_buf())
}

pub fn normalize_member(path: &str) -> Result<String, String> {
    let replaced = path.replace('\\', "/");
    let mut parts: Vec<&str> = Vec::new();
    for seg in replaced.split('/') {
        if seg.is_empty() || seg == "." {
            continue;
        }
        if seg == ".." {
            return Err(format!("Unsafe VPK member path: {path:?}"));
        }
        parts.push(seg);
    }
    if parts.is_empty() {
        return Err(format!("Unsafe VPK member path: {path:?}"));
    }
    Ok(parts.join("/"))
}

pub fn is_decoy_member(member: &str) -> bool {
    member.contains('"')
}

fn read_u32_le<R: Read>(r: &mut R) -> Result<u32, String> {
    let mut buf = [0u8; 4];
    r.read_exact(&mut buf).map_err(|e| e.to_string())?;
    Ok(u32::from_le_bytes(buf))
}

fn read_cstring<R: Read>(r: &mut R) -> Result<String, String> {
    let mut bytes = Vec::new();
    let mut b = [0u8; 1];
    loop {
        match r.read(&mut b) {
            Ok(0) => return Err("Unexpected end of VPK directory tree".to_string()),
            Ok(_) => {
                if b[0] == 0 {
                    return Ok(String::from_utf8_lossy(&bytes).into_owned());
                }
                bytes.push(b[0]);
            }
            Err(e) => return Err(e.to_string()),
        }
    }
}

impl VpkArchive {
    pub fn open(path: &Path) -> Result<Self, String> {
        let file = File::open(path).map_err(|e| format!("Failed to open {}: {e}", path.display()))?;
        let mut stream = BufReader::new(file);

        let mut header12 = [0u8; 12];
        if stream.read_exact(&mut header12).is_err() {
            return Err("File is too short to be a VPK".to_string());
        }
        let signature = u32::from_le_bytes(header12[0..4].try_into().unwrap());
        let version = u32::from_le_bytes(header12[4..8].try_into().unwrap());
        let tree_size = u32::from_le_bytes(header12[8..12].try_into().unwrap());

        if signature != VPK_SIGNATURE {
            return Err("Invalid VPK signature".to_string());
        }
        let header_size: u64 = match version {
            1 => 12,
            2 => {
                let mut extra = [0u8; 16];
                if stream.read_exact(&mut extra).is_err() {
                    return Err("Incomplete VPK v2 header".to_string());
                }
                28
            }
            other => return Err(format!("Unsupported VPK version: {other}")),
        };

        let tree_end = header_size + u64::from(tree_size);
        let mut entries = BTreeMap::new();

        while stream.stream_position().map_err(|e| e.to_string())? < tree_end {
            let extension = read_cstring(&mut stream)?;
            if extension.is_empty() {
                break;
            }
            loop {
                let directory = read_cstring(&mut stream)?;
                if directory.is_empty() {
                    break;
                }
                loop {
                    let stem = read_cstring(&mut stream)?;
                    if stem.is_empty() {
                        break;
                    }
                    let mut meta = [0u8; 18];
                    if stream.read_exact(&mut meta).is_err() {
                        return Err("Incomplete VPK entry".to_string());
                    }
                    let crc = u32::from_le_bytes(meta[0..4].try_into().unwrap());
                    let preload_len = u16::from_le_bytes(meta[4..6].try_into().unwrap());
                    let archive_index = u16::from_le_bytes(meta[6..8].try_into().unwrap());
                    let offset = u32::from_le_bytes(meta[8..12].try_into().unwrap());
                    let length = u32::from_le_bytes(meta[12..16].try_into().unwrap());
                    let terminator = u16::from_le_bytes(meta[16..18].try_into().unwrap());
                    if terminator != 0xFFFF {
                        return Err("Invalid VPK entry terminator".to_string());
                    }
                    let mut preload = vec![0u8; usize::from(preload_len)];
                    if preload_len > 0 {
                        stream
                            .read_exact(&mut preload)
                            .map_err(|_| "Incomplete VPK preload".to_string())?;
                    }
                    let dirname = if directory == " " { "" } else { directory.as_str() };
                    let suffix = if extension == " " {
                        String::new()
                    } else {
                        format!(".{extension}")
                    };
                    let raw_member = if dirname.is_empty() {
                        format!("{stem}{suffix}")
                    } else {
                        format!("{dirname}/{stem}{suffix}")
                    };
                    let member = normalize_member(&raw_member)?;
                    entries.insert(
                        member.clone(),
                        VpkEntry {
                            path: member,
                            crc32: crc,
                            preload,
                            archive_index,
                            offset,
                            length,
                        },
                    );
                }
            }
        }

        if stream.stream_position().map_err(|e| e.to_string())? > tree_end {
            return Err("VPK directory tree exceeds its declared size".to_string());
        }

        Ok(Self {
            path: path.to_path_buf(),
            version,
            entries,
            data_offset: tree_end,
        })
    }

    #[allow(dead_code)]
    pub fn file_list(&self) -> Vec<String> {
        self.entries.keys().cloned().collect()
    }

    pub fn has_decoy_entries(&self) -> bool {
        self.entries.keys().any(|k| is_decoy_member(k))
    }

    fn part_path(&self, archive_index: u16) -> PathBuf {
        let name = self
            .path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("pak01_dir.vpk");
        let lower = name.to_ascii_lowercase();
        let prefix = if lower.ends_with("_dir.vpk") {
            &name[..name.len() - 8]
        } else {
            self.path.file_stem().and_then(|s| s.to_str()).unwrap_or("pak01")
        };
        self.path.with_file_name(format!("{prefix}_{archive_index:03}.vpk"))
    }

    pub fn read(&self, member: &str, verify_crc: bool) -> Result<Vec<u8>, String> {
        let key = normalize_member(member)?;
        let entry = self
            .entries
            .get(&key)
            .ok_or_else(|| format!("VPK member not found: {key}"))?;

        let (source, position) = if entry.archive_index == EMBEDDED_ARCHIVE {
            (self.path.clone(), self.data_offset + u64::from(entry.offset))
        } else {
            (self.part_path(entry.archive_index), u64::from(entry.offset))
        };

        let mut file = File::open(&source)
            .map_err(|e| format!("Failed to open archive part {}: {e}", source.display()))?;
        file.seek(SeekFrom::Start(position)).map_err(|e| e.to_string())?;
        let mut payload = vec![0u8; entry.length as usize];
        if let Err(_) = file.read_exact(&mut payload) {
            return Err(format!("Incomplete data for {key}"));
        }

        let mut data = Vec::with_capacity(entry.preload.len() + payload.len());
        data.extend_from_slice(&entry.preload);
        data.extend_from_slice(&payload);

        if verify_crc {
            let mut hasher = Hasher::new();
            hasher.update(&data);
            if hasher.finalize() != entry.crc32 {
                return Err(format!("CRC mismatch for {key}"));
            }
        }
        Ok(data)
    }

    pub fn extract_all(
        &self,
        destination: &Path,
        verify_crc: bool,
        skip_decoy_entries: bool,
    ) -> Result<usize, String> {
        fs::create_dir_all(destination).map_err(|e| e.to_string())?;
        let mut count = 0usize;
        for member in self.entries.keys() {
            if skip_decoy_entries && is_decoy_member(member) {
                continue;
            }
            let mut target = destination.to_path_buf();
            for part in member.split('/') {
                target.push(part);
            }
            if let Some(parent) = target.parent() {
                fs::create_dir_all(parent).map_err(|e| e.to_string())?;
            }
            let data = self.read(member, verify_crc)?;
            fs::write(&target, data).map_err(|e| e.to_string())?;
            count += 1;
        }
        Ok(count)
    }
}

fn tree_name(path: &str) -> Result<(String, String, String), String> {
    let norm = normalize_member(path)?;
    let (directory, file_name) = match norm.rsplit_once('/') {
        Some((dir, name)) => (dir.to_string(), name.to_string()),
        None => (" ".to_string(), norm),
    };
    let (stem, extension) = match file_name.rsplit_once('.') {
        Some((s, ext)) if !s.is_empty() && !ext.is_empty() => (s.to_string(), ext.to_string()),
        _ => (file_name, " ".to_string()),
    };
    Ok((extension, directory, stem))
}

#[allow(dead_code)]
enum PayloadSource {
    Bytes(Vec<u8>),
    File(PathBuf),
}

fn file_crc32_and_size(path: &Path) -> Result<(u32, u64), String> {
    let mut file = File::open(path).map_err(|e| e.to_string())?;
    let mut hasher = Hasher::new();
    let mut size = 0u64;
    let mut buf = vec![0u8; CHUNK_SIZE];
    loop {
        let n = file.read(&mut buf).map_err(|e| e.to_string())?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
        size += n as u64;
    }
    Ok((hasher.finalize(), size))
}

fn write_vpk_v1(
    sources: Vec<(String, u32, u64, PayloadSource)>,
    output_path: &Path,
) -> Result<usize, String> {
    // Group by case-folded (extension -> directory -> stem)
    let mut grouped: BTreeMap<String, BTreeMap<String, Vec<(String, usize)>>> = BTreeMap::new();
    let mut indexed: Vec<(u32, u64, PayloadSource)> = Vec::with_capacity(sources.len());

    for (idx, (rel_path, crc, size, src)) in sources.into_iter().enumerate() {
        let (ext, dir, stem) = tree_name(&rel_path)?;
        grouped
            .entry(ext)
            .or_default()
            .entry(dir)
            .or_default()
            .push((stem, idx));
        indexed.push((crc, size, src));
    }

    let mut ext_keys: Vec<String> = grouped.keys().cloned().collect();
    ext_keys.sort_by_key(|s| s.to_lowercase());

    let mut tree: Vec<u8> = Vec::new();
    let mut write_order: Vec<usize> = Vec::with_capacity(indexed.len());
    let mut offset: u64 = 0;

    for ext in ext_keys {
        tree.extend_from_slice(ext.as_bytes());
        tree.push(0);

        let dirs = grouped.get(&ext).unwrap();
        let mut dir_keys: Vec<String> = dirs.keys().cloned().collect();
        dir_keys.sort_by_key(|s| s.to_lowercase());

        for dir in dir_keys {
            tree.extend_from_slice(dir.as_bytes());
            tree.push(0);

            let mut stems = dirs.get(&dir).unwrap().clone();
            stems.sort_by_key(|(s, _)| s.to_lowercase());

            for (stem, idx) in stems {
                let (crc, size, _) = &indexed[idx];
                if offset + *size > u64::from(u32::MAX) {
                    return Err("Embedded VPK v1 payload exceeds the 4 GiB offset limit".to_string());
                }
                tree.extend_from_slice(stem.as_bytes());
                tree.push(0);
                tree.extend_from_slice(&crc.to_le_bytes());
                tree.extend_from_slice(&0u16.to_le_bytes());
                tree.extend_from_slice(&EMBEDDED_ARCHIVE.to_le_bytes());
                tree.extend_from_slice(&(offset as u32).to_le_bytes());
                tree.extend_from_slice(&(*size as u32).to_le_bytes());
                tree.extend_from_slice(&0xFFFFu16.to_le_bytes());
                offset += *size;
                write_order.push(idx);
            }
            tree.push(0);
        }
        tree.push(0);
    }
    tree.push(0);

    if let Some(parent) = output_path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let tmp_name = format!(
        "{}.tmp",
        output_path
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or("pak01_dir.vpk")
    );
    let temporary = output_path.with_file_name(tmp_name);

    let write_res: io::Result<()> = (|| {
        let file = File::create(&temporary)?;
        let mut writer = BufWriter::with_capacity(CHUNK_SIZE, file);
        writer.write_all(&VPK_SIGNATURE.to_le_bytes())?;
        writer.write_all(&1u32.to_le_bytes())?;
        writer.write_all(&(tree.len() as u32).to_le_bytes())?;
        writer.write_all(&tree)?;

        let mut buf = vec![0u8; CHUNK_SIZE];
        for idx in &write_order {
            match &indexed[*idx].2 {
                PayloadSource::Bytes(bytes) => writer.write_all(bytes)?,
                PayloadSource::File(path) => {
                    let mut src = File::open(path)?;
                    loop {
                        let n = src.read(&mut buf)?;
                        if n == 0 {
                            break;
                        }
                        writer.write_all(&buf[..n])?;
                    }
                }
            }
        }
        writer.flush()?;
        Ok(())
    })();

    if let Err(err) = write_res {
        let _ = fs::remove_file(&temporary);
        return Err(err.to_string());
    }
    if let Err(err) = fs::rename(&temporary, output_path) {
        let _ = fs::remove_file(&temporary);
        return Err(err.to_string());
    }
    Ok(write_order.len())
}

#[allow(dead_code)]
pub fn build_vpk<'a, I>(files: I, output_path: &Path) -> Result<(), String>
where
    I: IntoIterator<Item = (&'a str, &'a [u8])>,
{
    let mut map: BTreeMap<String, Vec<u8>> = BTreeMap::new();
    for (name, data) in files {
        map.insert(normalize_member(name)?, data.to_vec());
    }
    let sources = map
        .into_iter()
        .map(|(path, data)| {
            let mut hasher = Hasher::new();
            hasher.update(&data);
            let crc = hasher.finalize();
            let size = data.len() as u64;
            (path, crc, size, PayloadSource::Bytes(data))
        })
        .collect();
    write_vpk_v1(sources, output_path)?;
    Ok(())
}

fn collect_files(root: &Path, current: &Path, out: &mut Vec<PathBuf>) -> Result<(), String> {
    let mut entries: Vec<PathBuf> = fs::read_dir(current)
        .map_err(|e| e.to_string())?
        .filter_map(|e| e.ok().map(|d| d.path()))
        .collect();
    entries.sort();
    for path in entries {
        if path.is_dir() {
            collect_files(root, &path, out)?;
        } else if path.is_file() {
            out.push(path);
        }
    }
    Ok(())
}

pub fn build_vpk_from_directory(source: &Path, output_path: &Path) -> Result<usize, String> {
    let mut paths = Vec::new();
    collect_files(source, source, &mut paths)?;
    let mut sources = Vec::with_capacity(paths.len());
    for path in paths {
        let rel = path
            .strip_prefix(source)
            .map_err(|e| e.to_string())?
            .to_string_lossy()
            .replace('\\', "/");
        let (crc, size) = file_crc32_and_size(&path)?;
        sources.push((normalize_member(&rel)?, crc, size, PayloadSource::File(path)));
    }
    write_vpk_v1(sources, output_path)
}

#[allow(dead_code)]
fn _unused_check() -> u32 {
    let _ = read_u32_le::<&[u8]>;
    0
}

#[cfg(test)]
mod tests {
    use super::*;
    use tempfile::TempDir;

    #[test]
    fn vpk_round_trip() {
        let tmp = TempDir::new().unwrap();
        let output = tmp.path().join("sample.vpk");
        let items: &[(&str, &[u8])] = &[
            ("scripts/items/items_game.txt", b"\"items_game\"\n{\n}\n"),
            ("resource/readme.txt", b"hello"),
            ("root_file", &[0u8, 1, 2, 3, 4, 5]),
        ];
        build_vpk(items.iter().copied(), &output).unwrap();

        let archive = VpkArchive::open(&output).unwrap();
        assert_eq!(archive.version, 1);
        assert_eq!(
            archive.file_list(),
            vec![
                "resource/readme.txt",
                "root_file",
                "scripts/items/items_game.txt",
            ]
        );
        for (member, payload) in items {
            assert_eq!(archive.read(member, true).unwrap(), *payload);
        }
    }

    #[test]
    fn extract_all_works() {
        let tmp = TempDir::new().unwrap();
        let archive_path = tmp.path().join("sample.vpk");
        build_vpk([("a/b.txt", b"content".as_slice())], &archive_path).unwrap();
        let dest = tmp.path().join("out");
        let count = VpkArchive::open(&archive_path)
            .unwrap()
            .extract_all(&dest, true, false)
            .unwrap();
        assert_eq!(count, 1);
        assert_eq!(fs::read(dest.join("a/b.txt")).unwrap(), b"content");
    }

    #[test]
    fn resolves_numbered_data_part() {
        let tmp = TempDir::new().unwrap();
        let data_part = tmp.path().join("pak01_000.vpk");
        let dir_archive = tmp.path().join("pak01_dir.vpk");
        fs::write(&data_part, b"external").unwrap();
        build_vpk([("entry.txt", b"index".as_slice())], &dir_archive).unwrap();

        assert_eq!(resolve_vpk_directory_path(&data_part).unwrap(), dir_archive);
    }

    #[test]
    fn rejects_orphan_data_part() {
        let tmp = TempDir::new().unwrap();
        let data_part = tmp.path().join("pak01_000.vpk");
        fs::write(&data_part, b"external").unwrap();
        let err = resolve_vpk_directory_path(&data_part).unwrap_err();
        assert!(err.contains("matching directory archive was not found"));
    }

    #[test]
    fn skips_decoy_and_spoofed_crc_when_relaxed() {
        let tmp = TempDir::new().unwrap();
        let archive_path = tmp.path().join("obfuscated.vpk");
        build_vpk(
            [
                ("\"", b"trap".as_slice()),
                ("scripts/items/items_game.txt\"", b"decoy".as_slice()),
                ("scripts/items/items_game.txt", b"\"items_game\"\n{\n}\n".as_slice()),
            ],
            &archive_path,
        )
        .unwrap();

        let mut raw = fs::read(&archive_path).unwrap();
        let needle = b"items_game\0";
        let pos = raw.windows(needle.len()).position(|w| w == needle).unwrap() + needle.len();
        raw[pos] ^= 0xFF;
        fs::write(&archive_path, &raw).unwrap();

        let archive = VpkArchive::open(&archive_path).unwrap();
        assert!(archive.extract_all(&tmp.path().join("strict"), true, false).is_err());

        let relaxed = tmp.path().join("relaxed");
        let count = archive.extract_all(&relaxed, false, true).unwrap();
        assert_eq!(count, 1);
        assert_eq!(
            fs::read(relaxed.join("scripts/items/items_game.txt")).unwrap(),
            b"\"items_game\"\n{\n}\n"
        );
    }
}
