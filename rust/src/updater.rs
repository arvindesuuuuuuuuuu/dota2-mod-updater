use std::fs;
use std::path::{Path, PathBuf};
use tempfile::TempDir;

use crate::keyvalues::{MergeStats, merge_items_game};
use crate::paths::{ORIGINAL_VPK_REL, is_dota_directory, rel_path};
use crate::vpk::{VpkArchive, build_vpk_from_directory, resolve_vpk_directory_path};

pub const ITEMS_GAME: &str = "scripts/items/items_game.txt";
pub const MOD_INSTALL_REL: &str = "game/Dota2SkinChanger/pak01_dir.vpk";

#[derive(Debug, Clone)]
pub struct UpdateResult {
    pub output_path: PathBuf,
    pub backup_path: Option<PathBuf>,
    pub install_path: Option<PathBuf>,
    pub files_written: usize,
    pub merge: MergeStats,
}

pub fn update_mod_vpk<F>(
    dota_directory: &Path,
    mod_vpk_input: &Path,
    create_backup: bool,
    install_mod: bool,
    mut log: F,
) -> Result<UpdateResult, String>
where
    F: FnMut(&str),
{
    let mod_vpk = resolve_vpk_directory_path(mod_vpk_input)?;
    let original_vpk = rel_path(dota_directory, ORIGINAL_VPK_REL);

    if !is_dota_directory(dota_directory) {
        return Err(format!("Original VPK not found: {}", original_vpk.display()));
    }
    if !mod_vpk.is_file() {
        return Err(format!("Modded VPK not found: {}", mod_vpk.display()));
    }
    if mod_vpk_input != mod_vpk {
        log(&format!(
            "Selected a numbered VPK data part; using its archive index: {}",
            mod_vpk.display()
        ));
    }
    if fs::canonicalize(&original_vpk).ok() == fs::canonicalize(&mod_vpk).ok() {
        return Err("Select a modded VPK, not Dota 2's original pak01_dir.vpk".to_string());
    }

    let temp = TempDir::with_prefix("dota2_mod_updater_").map_err(|e| e.to_string())?;
    let extracted = temp.path().join("mod");

    log("[1/5] Extracting modded VPK...");
    let mod_archive = VpkArchive::open(&mod_vpk)?;
    let has_decoys = mod_archive.has_decoy_entries();
    let count = match mod_archive.extract_all(&extracted, true, has_decoys) {
        Ok(n) => n,
        Err(err) if err.contains("CRC mismatch") || err.contains('"') => {
            let _ = fs::remove_dir_all(&extracted);
            log("  Obfuscated VPK checksums/decoy entries detected; retrying compatibility extraction...");
            mod_archive.extract_all(&extracted, false, true)?
        }
        Err(err) => return Err(err),
    };
    log(&format!("  Extracted {count} files"));

    let mod_items_path = rel_path(&extracted, ITEMS_GAME);
    if !mod_items_path.is_file() {
        return Err(format!("{ITEMS_GAME} was not found in the modded VPK"));
    }

    log("[2/5] Reading modded items_game.txt...");
    let mod_bytes = fs::read(&mod_items_path).map_err(|e| e.to_string())?;
    let mod_text = String::from_utf8_lossy(&mod_bytes);

    log("[3/5] Extracting original items_game.txt from Dota 2...");
    let official_archive = VpkArchive::open(&original_vpk)?;
    let official_bytes = official_archive.read(ITEMS_GAME, true)?;
    let official_text = String::from_utf8_lossy(&official_bytes);

    log("[4/5] Merging item customizations...");
    let (merged_text, stats) = merge_items_game(&official_text, &mod_text)?;
    log(&format!(
        "  Common: {} | Patched: {} | Unchanged: {} | Added: {}",
        stats.common, stats.patched, stats.unchanged, stats.added
    ));
    fs::write(&mod_items_path, merged_text.as_bytes()).map_err(|e| e.to_string())?;

    let localization = rel_path(&extracted, "resource/localization");
    if localization.is_dir() {
        fs::remove_dir_all(&localization).map_err(|e| e.to_string())?;
        log("  Removed resource/localization");
    }

    let backup_path = if create_backup {
        let bak_name = format!(
            "{}.bak",
            mod_vpk
                .file_name()
                .and_then(|s| s.to_str())
                .unwrap_or("pak01_dir.vpk")
        );
        let bak = mod_vpk.with_file_name(bak_name);
        fs::copy(&mod_vpk, &bak).map_err(|e| e.to_string())?;
        log(&format!(
            "  Backup: {}",
            bak.file_name().and_then(|s| s.to_str()).unwrap_or("backup.bak")
        ));
        Some(bak)
    } else {
        None
    };

    log("[5/5] Rebuilding VPK in place...");
    let files_written = build_vpk_from_directory(&extracted, &mod_vpk)?;
    log(&format!("  Wrote {files_written} files"));

    let install_path = if install_mod {
        let target = rel_path(dota_directory, MOD_INSTALL_REL);
        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        if fs::canonicalize(&target).ok() != fs::canonicalize(&mod_vpk).ok() {
            fs::copy(&mod_vpk, &target).map_err(|e| e.to_string())?;
        }
        log(&format!("  Installed mod: {}", target.display()));
        Some(target)
    } else {
        None
    };

    log(if install_path.is_some() {
        "DONE! VPK updated and installed."
    } else {
        "DONE! VPK updated in place."
    });

    Ok(UpdateResult {
        output_path: mod_vpk,
        backup_path,
        install_path,
        files_written,
        merge: stats,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::keyvalues::tests::{MODDED_SAMPLE, OFFICIAL_SAMPLE};
    use crate::vpk::build_vpk;

    #[test]
    fn numbered_vpk_updates_directory_archive() {
        let tmp = TempDir::new().unwrap();
        let dota = tmp.path().join("dota 2 beta");
        let original = rel_path(&dota, ORIGINAL_VPK_REL);
        fs::create_dir_all(original.parent().unwrap()).unwrap();
        build_vpk([(ITEMS_GAME, OFFICIAL_SAMPLE.as_bytes())], &original).unwrap();

        let data_part = tmp.path().join("pak01_000.vpk");
        fs::write(&data_part, b"leave untouched").unwrap();
        let dir_archive = tmp.path().join("pak01_dir.vpk");
        build_vpk([(ITEMS_GAME, MODDED_SAMPLE.as_bytes())], &dir_archive).unwrap();
        let orig_bytes = fs::read(&dir_archive).unwrap();

        let res = update_mod_vpk(&dota, &data_part, true, false, |_| {}).unwrap();
        assert_eq!(res.output_path, dir_archive);
        assert_eq!(res.backup_path, Some(tmp.path().join("pak01_dir.vpk.bak")));
        assert_eq!(fs::read(res.backup_path.unwrap()).unwrap(), orig_bytes);
        assert_eq!(fs::read(&data_part).unwrap(), b"leave untouched");
        let updated = VpkArchive::open(&dir_archive).unwrap();
        assert!(String::from_utf8_lossy(&updated.read(ITEMS_GAME, true).unwrap()).contains("custom_name"));
    }

    #[test]
    fn end_to_end_creates_backup_and_removes_localization() {
        let tmp = TempDir::new().unwrap();
        let dota = tmp.path().join("dota 2 beta");
        let original = rel_path(&dota, ORIGINAL_VPK_REL);
        fs::create_dir_all(original.parent().unwrap()).unwrap();
        build_vpk([(ITEMS_GAME, OFFICIAL_SAMPLE.as_bytes())], &original).unwrap();

        let mod_vpk = tmp.path().join("custom.vpk");
        build_vpk(
            [
                (ITEMS_GAME, MODDED_SAMPLE.as_bytes()),
                ("resource/localization/english.txt", b"removed"),
                ("materials/custom.vmat_c", b"preserved"),
            ],
            &mod_vpk,
        )
        .unwrap();
        let orig_mod = fs::read(&mod_vpk).unwrap();

        let res = update_mod_vpk(&dota, &mod_vpk, true, true, |_| {}).unwrap();
        assert_eq!(res.backup_path, Some(tmp.path().join("custom.vpk.bak")));
        assert_eq!(fs::read(res.backup_path.unwrap()).unwrap(), orig_mod);
        let expected_install = rel_path(&dota, MOD_INSTALL_REL);
        assert_eq!(res.install_path.as_ref(), Some(&expected_install));
        assert_eq!(fs::read(&expected_install).unwrap(), fs::read(&mod_vpk).unwrap());

        let updated = VpkArchive::open(&mod_vpk).unwrap();
        assert!(!updated.file_list().iter().any(|p| p == "resource/localization/english.txt"));
        assert_eq!(updated.read("materials/custom.vmat_c", true).unwrap(), b"preserved");
    }

    #[test]
    fn handles_spoofed_crc_and_decoy_entries() {
        let tmp = TempDir::new().unwrap();
        let dota = tmp.path().join("dota 2 beta");
        let original = rel_path(&dota, ORIGINAL_VPK_REL);
        fs::create_dir_all(original.parent().unwrap()).unwrap();
        build_vpk([(ITEMS_GAME, OFFICIAL_SAMPLE.as_bytes())], &original).unwrap();

        let mod_vpk = tmp.path().join("obfuscated.vpk");
        build_vpk(
            [
                ("\"", b"trap".as_slice()),
                ("8213/heroes/omniknight/head.vmesh_c\"", b"".as_slice()),
                (ITEMS_GAME, MODDED_SAMPLE.as_bytes()),
                ("materials/custom.vmat_c", b"preserved".as_slice()),
            ],
            &mod_vpk,
        )
        .unwrap();

        let mut raw = fs::read(&mod_vpk).unwrap();
        let needle = b"custom\0";
        let pos = raw.windows(needle.len()).position(|w| w == needle).unwrap() + needle.len();
        raw[pos] ^= 0xFF;
        fs::write(&mod_vpk, &raw).unwrap();

        let res = update_mod_vpk(&dota, &mod_vpk, false, false, |_| {}).unwrap();
        assert_eq!(res.files_written, 2);
        let updated = VpkArchive::open(&mod_vpk).unwrap();
        assert_eq!(
            updated.file_list(),
            vec!["materials/custom.vmat_c", ITEMS_GAME]
        );
    }
}
