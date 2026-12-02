use std::collections::HashSet;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use regex::Regex;

pub const ORIGINAL_VPK_REL: &str = "game/dota/pak01_dir.vpk";
pub const GAMEINFO_REL: &str = "game/dota/gameinfo.gi";
pub const BRANCH_GAMEINFO_REL: &str = "game/dota/gameinfo_branchspecific.gi";
pub const WIN64_SIGNATURES_REL: &str = "game/bin/win64/dota.signatures";
pub const LINUX_SIGNATURES_REL: &str = "game/bin/linuxsteamrt64/dota.signatures";

pub fn rel_path(root: &Path, rel: &str) -> PathBuf {
    let mut out = root.to_path_buf();
    for part in rel.split('/') {
        out.push(part);
    }
    out
}

#[cfg(windows)]
fn registry_steam_roots() -> Vec<PathBuf> {
    use winreg::RegKey;
    use winreg::enums::{HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE};

    let mut roots = Vec::new();
    let queries = [
        (HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ];
    for (hive, subkey, value_name) in queries {
        if let Ok(key) = RegKey::predef(hive).open_subkey(subkey) {
            if let Ok(raw) = key.get_value::<String, _>(value_name) {
                let trimmed = raw.trim();
                if !trimmed.is_empty() {
                    roots.push(PathBuf::from(trimmed));
                }
            }
        }
    }
    roots
}

fn home_dir() -> Option<PathBuf> {
    #[cfg(windows)]
    {
        env::var_os("USERPROFILE")
            .or_else(|| env::var_os("HOME"))
            .map(PathBuf::from)
    }
    #[cfg(not(windows))]
    {
        env::var_os("HOME").map(PathBuf::from)
    }
}

pub fn steam_roots() -> Vec<PathBuf> {
    steam_roots_with(home_dir(), env::var("XDG_DATA_HOME").ok())
}

pub(crate) fn steam_roots_with(home: Option<PathBuf>, xdg_data_home: Option<String>) -> Vec<PathBuf> {
    let mut roots = Vec::new();

    #[cfg(windows)]
    {
        roots.extend(registry_steam_roots());
        let pf86 = env::var("PROGRAMFILES(X86)").unwrap_or_else(|_| r"C:\Program Files (x86)".into());
        let pf = env::var("PROGRAMFILES").unwrap_or_else(|_| r"C:\Program Files".into());
        roots.push(PathBuf::from(pf86).join("Steam"));
        roots.push(PathBuf::from(pf).join("Steam"));
        for drive in ['C', 'D', 'E', 'F', 'G', 'H'] {
            for name in ["Steam", "SteamLibrary"] {
                roots.push(PathBuf::from(format!("{drive}:/{name}")));
                roots.push(PathBuf::from(format!("{drive}:/Games/{name}")));
            }
        }
        return roots;
    }

    if let Some(xdg) = xdg_data_home {
        let trimmed = xdg.trim();
        if !trimmed.is_empty() {
            roots.push(PathBuf::from(trimmed).join("Steam"));
        }
    }

    if let Some(home) = home {
        roots.extend([
            home.join(".steam/steam"),
            home.join(".steam/debian-installation"),
            home.join(".steam/root"),
            home.join(".local/share/Steam"),
            home.join("snap/steam/common/.local/share/Steam"),
            home.join("snap/steam/common/.steam/steam"),
            home.join("snap/steam/common/.steam/debian-installation"),
            home.join(".var/app/com.valvesoftware.Steam/.local/share/Steam"),
            home.join(".var/app/com.valvesoftware.Steam/.steam/steam"),
        ]);
    }
    roots
}

pub fn library_folders(steam_root: &Path) -> Vec<PathBuf> {
    let mut result = vec![steam_root.to_path_buf()];
    let re = Regex::new(r#""path"\s+"([^"]+)""#).expect("valid regex");
    let configs = [
        steam_root.join("steamapps").join("libraryfolders.vdf"),
        steam_root.join("config").join("libraryfolders.vdf"),
    ];

    for config in configs {
        let Ok(bytes) = fs::read(&config) else {
            continue;
        };
        let text = String::from_utf8_lossy(&bytes);
        for cap in re.captures_iter(&text) {
            let candidate = PathBuf::from(cap[1].replace(r"\\", r"\"));
            if !result.contains(&candidate) {
                result.push(candidate);
            }
        }
    }
    result
}

pub fn is_dota_directory(path: &Path) -> bool {
    let as_str = path.to_string_lossy();
    if as_str.trim().is_empty() {
        return false;
    }
    rel_path(path, ORIGINAL_VPK_REL).is_file()
}

pub fn find_signatures_path(dota_directory: &Path) -> PathBuf {
    let win64 = rel_path(dota_directory, WIN64_SIGNATURES_REL);
    let linux64 = rel_path(dota_directory, LINUX_SIGNATURES_REL);

    if cfg!(target_os = "linux") {
        if linux64.is_file() {
            return linux64;
        }
        if win64.is_file() {
            return win64;
        }
        if rel_path(dota_directory, "game/bin/linuxsteamrt64").is_dir() {
            return linux64;
        }
        return win64;
    }

    if win64.is_file() {
        return win64;
    }
    if linux64.is_file() {
        return linux64;
    }
    win64
}

pub fn find_dota2_dir() -> Option<PathBuf> {
    find_dota2_dir_in(steam_roots())
}

pub(crate) fn find_dota2_dir_in(roots: Vec<PathBuf>) -> Option<PathBuf> {
    let mut seen = HashSet::new();
    for steam_root in roots {
        for library in library_folders(&steam_root) {
            let candidate = library.join("steamapps").join("common").join("dota 2 beta");
            let normalized = fs::canonicalize(&candidate).unwrap_or_else(|_| candidate.clone());
            if !seen.insert(normalized) {
                continue;
            }
            if is_dota_directory(&candidate) {
                return Some(candidate);
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use tempfile::TempDir;

    fn make_fake_dota(root: &Path) -> PathBuf {
        let vpk = rel_path(root, ORIGINAL_VPK_REL);
        fs::create_dir_all(vpk.parent().unwrap()).unwrap();
        fs::write(&vpk, b"vpk").unwrap();
        root.to_path_buf()
    }

    #[test]
    fn detects_snap_steam() {
        let tmp = TempDir::new().unwrap();
        let home = tmp.path().to_path_buf();
        let snap_steam = home.join("snap/steam/common/.local/share/Steam");
        let expected = make_fake_dota(&snap_steam.join("steamapps/common/dota 2 beta"));

        let roots = steam_roots_with(Some(home), None);
        assert_eq!(find_dota2_dir_in(roots), Some(expected));
    }

    #[test]
    fn reads_config_libraryfolders_vdf() {
        let tmp = TempDir::new().unwrap();
        let home = tmp.path().join("home");
        let steam_root = home.join(".local/share/Steam");
        fs::create_dir_all(steam_root.join("config")).unwrap();
        let external = tmp.path().join("mnt/games/SteamLibrary");
        let expected = make_fake_dota(&external.join("steamapps/common/dota 2 beta"));
        fs::write(
            steam_root.join("config/libraryfolders.vdf"),
            format!("\"libraryfolders\"\n{{\n\t\"1\"\n\t{{\n\t\t\"path\"\t\t\"{}\"\n\t}}\n}}\n", external.display()),
        )
        .unwrap();

        let roots = steam_roots_with(Some(home), None);
        assert_eq!(find_dota2_dir_in(roots), Some(expected));
    }

    #[test]
    fn uses_xdg_data_home() {
        let tmp = TempDir::new().unwrap();
        let home = tmp.path().join("home");
        let xdg = tmp.path().join("xdg_data");
        let expected = make_fake_dota(&xdg.join("Steam/steamapps/common/dota 2 beta"));

        let roots = steam_roots_with(Some(home), Some(xdg.to_string_lossy().into_owned()));
        assert_eq!(find_dota2_dir_in(roots), Some(expected));
    }

    #[test]
    fn prefers_linux_sig_then_win64_fallback() {
        let tmp = TempDir::new().unwrap();
        let dota = tmp.path().join("dota 2 beta");
        fs::create_dir_all(rel_path(&dota, "game/bin/linuxsteamrt64")).unwrap();
        let win_sig = rel_path(&dota, WIN64_SIGNATURES_REL);
        fs::create_dir_all(win_sig.parent().unwrap()).unwrap();
        fs::write(&win_sig, b"win").unwrap();

        if cfg!(target_os = "linux") {
            assert_eq!(find_signatures_path(&dota), win_sig);
            let linux_sig = rel_path(&dota, LINUX_SIGNATURES_REL);
            fs::write(&linux_sig, b"linux").unwrap();
            assert_eq!(find_signatures_path(&dota), linux_sig);
        }
    }
}
