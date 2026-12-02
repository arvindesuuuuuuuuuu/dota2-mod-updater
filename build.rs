use std::env;
use std::path::PathBuf;
use std::process::Command;

fn main() {
    println!("cargo:rerun-if-changed=rust/app.rc");
    println!("cargo:rerun-if-changed=assets/dota2-mod-updater.ico");

    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("windows") {
        return;
    }

    let out_dir = PathBuf::from(env::var("OUT_DIR").expect("OUT_DIR"));
    let target_env = env::var("CARGO_CFG_TARGET_ENV").unwrap_or_default();

    if target_env == "msvc" {
        let res_path = out_dir.join("app.res");
        let status = Command::new("rc")
            .args(["/nologo", "/I", "assets", "/fo"])
            .arg(&res_path)
            .arg("rust/app.rc")
            .status();
        if matches!(status, Ok(s) if s.success()) {
            println!("cargo:rustc-link-arg-bin=dota2-mod-updater={}", res_path.display());
        } else {
            println!("cargo:warning=rc.exe unavailable; skipping Windows exe icon embedding.");
        }
        return;
    }

    let obj_path = out_dir.join("app_rc.o");
    let windres_candidates = ["windres", "x86_64-w64-mingw32-windres"];
    for tool in windres_candidates {
        let status = Command::new(tool)
            .args(["--include-dir=assets", "-O", "coff", "-i", "rust/app.rc", "-o"])
            .arg(&obj_path)
            .status();
        if matches!(status, Ok(s) if s.success()) {
            println!("cargo:rustc-link-arg-bin=dota2-mod-updater={}", obj_path.display());
            return;
        }
    }
    println!("cargo:warning=windres unavailable; skipping Windows exe icon embedding.");
}
