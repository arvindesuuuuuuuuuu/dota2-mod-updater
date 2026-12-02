#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod keyvalues;
mod matchmaking;
mod paths;
mod ui;
mod updater;
mod vpk;

use std::sync::Arc;

use eframe::egui;

const UPDATER_ICON_RGBA: &[u8] = include_bytes!("../../assets/dota2-mod-updater-64.rgba");
const FIXER_ICON_RGBA: &[u8] = include_bytes!("../../assets/dota2-fix-matchmaking-64.rgba");

fn load_icon(fix_mode: bool) -> Arc<egui::IconData> {
    let bytes = if fix_mode {
        FIXER_ICON_RGBA
    } else {
        UPDATER_ICON_RGBA
    };
    Arc::new(egui::IconData {
        rgba: bytes.to_vec(),
        width: 64,
        height: 64,
    })
}

fn main() -> eframe::Result<()> {
    let fix_mode = std::env::args().any(|a| a == "--fix-matchmaking");

    let (title, size) = if fix_mode {
        ("Fix Matchmaking", [360.0, 435.0])
    } else {
        ("Dota 2 Mod Updater", [380.0, 610.0])
    };

    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_decorations(false)
            .with_icon(load_icon(fix_mode))
            .with_inner_size(size)
            .with_min_inner_size(size)
            .with_max_inner_size(size)
            .with_resizable(false),
        ..Default::default()
    };

    eframe::run_native(
        title,
        options,
        Box::new(move |cc| {
            if fix_mode {
                Ok(Box::new(ui::FixMatchmakingApp::new(cc)))
            } else {
                Ok(Box::new(ui::UpdaterApp::new(cc)))
            }
        }),
    )
}
