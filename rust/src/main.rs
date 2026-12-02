#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod keyvalues;
mod matchmaking;
mod paths;
mod ui;
mod updater;
mod vpk;

use eframe::egui;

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
