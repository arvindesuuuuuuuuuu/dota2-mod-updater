use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver};
use std::thread;

use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke, Vec2};

use crate::matchmaking::{
    DEFAULT_MOD_FOLDER, MatchmakingStatus, detect_mod_folder, fix_matchmaking,
    inspect_matchmaking_state, is_dota_running, restore_vanilla_matchmaking,
};
use crate::paths::{find_dota2_dir, is_dota_directory};
use crate::updater::{UpdateResult, update_mod_vpk};
use crate::vpk::resolve_vpk_directory_path;

// Minimal Obsidian Palette
const BG: Color32 = Color32::from_rgb(0x0B, 0x0D, 0x14);
const CARD: Color32 = Color32::from_rgb(0x13, 0x16, 0x22);
const CARD_BORDER: Color32 = Color32::from_rgb(0x22, 0x27, 0x3B);
const INPUT_BG: Color32 = Color32::from_rgb(0x0D, 0x0F, 0x18);
const CONSOLE_BG: Color32 = Color32::from_rgb(0x09, 0x0B, 0x11);

const TEXT: Color32 = Color32::from_rgb(0xF8, 0xFA, 0xFC);
const MUTED: Color32 = Color32::from_rgb(0x8B, 0x95, 0xAA);
const SUBTLE: Color32 = Color32::from_rgb(0x56, 0x61, 0x78);

const ACCENT: Color32 = Color32::from_rgb(0xE1, 0x1D, 0x48);
const ACCENT_DISABLED: Color32 = Color32::from_rgb(0x28, 0x1E, 0x28);
const DISABLED_TEXT: Color32 = Color32::from_rgb(0x8E, 0x7E, 0x8A);
const BTN_NEUTRAL: Color32 = Color32::from_rgb(0x1E, 0x24, 0x38);
const LINK_BLUE: Color32 = Color32::from_rgb(0x60, 0xA5, 0xFA);

const SUCCESS: Color32 = Color32::from_rgb(0x34, 0xD3, 0x99);
const SUCCESS_BG: Color32 = Color32::from_rgb(0x0B, 0x2E, 0x26);
const WARNING: Color32 = Color32::from_rgb(0xFB, 0xBF, 0x24);
const WARNING_BG: Color32 = Color32::from_rgb(0x2E, 0x1E, 0x0B);
const ERROR: Color32 = Color32::from_rgb(0xF8, 0x71, 0x71);
const ERROR_BG: Color32 = Color32::from_rgb(0x2F, 0x12, 0x18);
const WORKING: Color32 = Color32::from_rgb(0x38, 0xBD, 0xF8);
const WORKING_BG: Color32 = Color32::from_rgb(0x0E, 0x24, 0x39);

#[derive(Clone, Copy)]
enum NoticeKind {
    Ready,
    Warning,
    Error,
    Working,
}

impl NoticeKind {
    fn colors(self) -> (Color32, Color32) {
        match self {
            Self::Ready => (SUCCESS_BG, SUCCESS),
            Self::Warning => (WARNING_BG, WARNING),
            Self::Error => (ERROR_BG, ERROR),
            Self::Working => (WORKING_BG, WORKING),
        }
    }
}

#[derive(Clone)]
enum LogLevel {
    Normal,
    Muted,
    Success,
    Error,
}

#[derive(Clone)]
struct LogLine {
    text: String,
    level: LogLevel,
}

#[derive(Clone)]
enum ModalKind {
    Info { title: String, body: String },
    Error { title: String, body: String },
    ConfirmUpdate { body: String },
    ConfirmCloseDotaFix,
    ConfirmCloseDotaRestore,
}

pub fn apply_theme(ctx: &egui::Context) {
    ctx.set_theme(egui::Theme::Dark);
    let mut style = (*ctx.style_of(egui::Theme::Dark)).clone();
    style.spacing.item_spacing = Vec2::new(6.0, 6.0);
    style.spacing.button_padding = Vec2::new(10.0, 5.0);

    let mut visuals = egui::Visuals::dark();
    visuals.panel_fill = BG;
    visuals.window_fill = CARD;
    visuals.window_stroke = Stroke::new(1.0, CARD_BORDER);
    visuals.window_corner_radius = CornerRadius::same(10);
    visuals.extreme_bg_color = INPUT_BG;
    visuals.selection.bg_fill = Color32::from_rgb(0x25, 0x63, 0xEB);
    visuals.selection.stroke = Stroke::new(1.0, TEXT);

    visuals.widgets.noninteractive.bg_fill = CARD;
    visuals.widgets.noninteractive.fg_stroke = Stroke::new(1.0, MUTED);
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0, CARD_BORDER);
    visuals.widgets.noninteractive.corner_radius = CornerRadius::same(6);

    visuals.widgets.inactive.bg_fill = BTN_NEUTRAL;
    visuals.widgets.inactive.weak_bg_fill = BTN_NEUTRAL;
    visuals.widgets.inactive.fg_stroke = Stroke::new(1.0, TEXT);
    visuals.widgets.inactive.bg_stroke = Stroke::new(1.0, CARD_BORDER);
    visuals.widgets.inactive.corner_radius = CornerRadius::same(6);

    visuals.widgets.hovered.bg_fill = Color32::from_rgb(0x2A, 0x32, 0x4D);
    visuals.widgets.hovered.weak_bg_fill = Color32::from_rgb(0x2A, 0x32, 0x4D);
    visuals.widgets.hovered.fg_stroke = Stroke::new(1.0, TEXT);
    visuals.widgets.hovered.bg_stroke = Stroke::new(1.0, Color32::from_rgb(0x4F, 0x62, 0xC0));
    visuals.widgets.hovered.corner_radius = CornerRadius::same(6);

    visuals.widgets.active.bg_fill = Color32::from_rgb(0x33, 0x3D, 0x5E);
    visuals.widgets.active.weak_bg_fill = Color32::from_rgb(0x33, 0x3D, 0x5E);
    visuals.widgets.active.fg_stroke = Stroke::new(1.0, TEXT);
    visuals.widgets.active.corner_radius = CornerRadius::same(6);

    style.visuals = visuals;
    ctx.set_style_of(egui::Theme::Dark, style);
}

fn card_frame() -> egui::Frame {
    egui::Frame::new()
        .fill(CARD)
        .stroke(Stroke::new(1.0, CARD_BORDER))
        .corner_radius(CornerRadius::same(8))
        .inner_margin(Margin::same(10))
}

fn render_titlebar(ui: &mut egui::Ui, ctx: &egui::Context, title: &str) {
    let resp = ui.horizontal(|ui| {
        ui.set_height(26.0);
        ui.add_space(2.0);
        ui.label(RichText::new("●").size(9.0).color(ACCENT));
        ui.label(RichText::new(title).size(11.5).strong().color(MUTED));

        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
            let close_btn = egui::Button::new(RichText::new("×").size(14.0).color(MUTED))
                .fill(Color32::TRANSPARENT)
                .stroke(Stroke::NONE)
                .min_size(Vec2::new(26.0, 22.0));
            if ui.add(close_btn).clicked() {
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }

            let min_btn = egui::Button::new(RichText::new("—").size(11.0).color(MUTED))
                .fill(Color32::TRANSPARENT)
                .stroke(Stroke::NONE)
                .min_size(Vec2::new(26.0, 22.0));
            if ui.add(min_btn).clicked() {
                ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(true));
            }
        });
    });

    let bar_rect = resp.response.rect;
    let mut drag_rect = bar_rect;
    drag_rect.max.x = (drag_rect.max.x - 62.0).max(drag_rect.min.x);
    let drag_resp = ui.interact(
        drag_rect,
        egui::Id::unique("titlebar_drag"),
        egui::Sense::click_and_drag(),
    );
    if drag_resp.drag_started_by(egui::PointerButton::Primary) {
        ctx.send_viewport_cmd(egui::ViewportCommand::StartDrag);
    }

    ui.painter().line_segment(
        [
            egui::Pos2::new(bar_rect.left(), bar_rect.bottom() + 2.0),
            egui::Pos2::new(bar_rect.right(), bar_rect.bottom() + 2.0),
        ],
        Stroke::new(1.0, CARD_BORDER),
    );
    ui.add_space(8.0);
}

fn render_header(ui: &mut egui::Ui, title: &str, subtitle: &str) {
    ui.label(RichText::new(title).size(16.0).strong().color(TEXT));
    ui.add_space(1.0);
    ui.label(RichText::new(subtitle).size(11.0).color(MUTED));
    ui.add_space(6.0);
}

fn render_status_banner(
    ui: &mut egui::Ui,
    kind: NoticeKind,
    text: &str,
    right_label: Option<&str>,
) {
    let (bg, fg) = kind.colors();
    egui::Frame::new()
        .fill(bg)
        .corner_radius(CornerRadius::same(6))
        .inner_margin(Margin::symmetric(10, 7))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("●").size(9.5).color(fg));
                let right_reserve = if right_label.is_some() { 42.0 } else { 0.0 };
                let text_w = (ui.available_width() - right_reserve).max(80.0);
                ui.allocate_ui(Vec2::new(text_w, 16.0), |ui| {
                    ui.add(egui::Label::new(RichText::new(text).size(11.5).strong().color(fg)).wrap());
                });
                if let Some(rl) = right_label {
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(
                            RichText::new(rl)
                                .size(11.0)
                                .monospace()
                                .strong()
                                .color(MUTED),
                        );
                    });
                }
            });
        });
}

fn render_path_field(
    ui: &mut egui::Ui,
    label: &str,
    value: &mut String,
    show_auto: bool,
) -> (bool, bool) {
    let mut clicked_auto = false;
    let mut clicked_browse = false;

    ui.horizontal(|ui| {
        ui.label(RichText::new(label).size(11.0).strong().color(MUTED));
        if show_auto {
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                let btn = egui::Button::new(RichText::new("Auto").size(11.0).strong().color(LINK_BLUE))
                    .fill(Color32::TRANSPARENT)
                    .stroke(Stroke::NONE);
                if ui.add(btn).clicked() {
                    clicked_auto = true;
                }
            });
        }
    });

    ui.horizontal(|ui| {
        let browse_w = 64.0;
        let input_w = (ui.available_width() - browse_w - 6.0).max(80.0);
        let edit_resp = ui.add_sized(
            [input_w, 26.0],
            egui::TextEdit::singleline(value)
                .font(egui::FontId::monospace(11.0))
                .text_color(TEXT)
                .margin(Margin::symmetric(8, 5)),
        );
        if !value.trim().is_empty() {
            edit_resp.on_hover_text(value.as_str());
        }
        if ui
            .add_sized(
                [browse_w, 26.0],
                egui::Button::new(RichText::new("Browse").size(11.5).strong().color(TEXT)),
            )
            .clicked()
        {
            clicked_browse = true;
        }
    });

    (clicked_auto, clicked_browse)
}

fn pick_dota_folder(current: &str) -> Option<PathBuf> {
    let mut dialog = rfd::FileDialog::new().set_title("Select Dota 2 Folder");
    let trimmed = current.trim();
    if !trimmed.is_empty() && Path::new(trimmed).is_dir() {
        dialog = dialog.set_directory(trimmed);
    }
    dialog.pick_folder()
}

fn pick_vpk_file(current_mod: &str, current_dota: &str) -> Option<PathBuf> {
    let mut dialog = rfd::FileDialog::new()
        .set_title("Select Mod VPK File")
        .add_filter("Valve Package", &["vpk"]);
    let mod_p = Path::new(current_mod.trim());
    let dota_p = Path::new(current_dota.trim());
    if let Some(parent) = mod_p.parent() {
        if parent.is_dir() {
            dialog = dialog.set_directory(parent);
        }
    } else if dota_p.is_dir() {
        dialog = dialog.set_directory(dota_p);
    }
    dialog.pick_file()
}

// -----------------------------------------------------------------------------
// PORTRAIT UPDATER APP (380x560)
// -----------------------------------------------------------------------------
enum WorkerMsg {
    Log(String),
    Done(UpdateResult, bool),
    Error(String),
}

pub struct UpdaterApp {
    dota_dir: String,
    mod_vpk: String,
    backup: bool,
    install_mod: bool,
    repair_matchmaking: bool,

    is_working: bool,
    step: usize,
    total_steps: usize,
    button_label: String,
    logs: Vec<LogLine>,
    modal: Option<ModalKind>,
    rx: Option<Receiver<WorkerMsg>>,
    last_completed: Option<String>,
}

impl UpdaterApp {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        apply_theme(&cc.egui_ctx);
        let mut app = Self {
            dota_dir: String::new(),
            mod_vpk: String::new(),
            backup: true,
            install_mod: true,
            repair_matchmaking: false,
            is_working: false,
            step: 0,
            total_steps: 5,
            button_label: "Update VPK".to_string(),
            logs: vec![LogLine {
                text: "Ready.".to_string(),
                level: LogLevel::Muted,
            }],
            modal: None,
            rx: None,
            last_completed: None,
        };
        app.auto_detect();
        app
    }

    fn push_log(&mut self, text: impl Into<String>, level: LogLevel) {
        self.logs.push(LogLine {
            text: text.into(),
            level,
        });
    }

    fn auto_detect(&mut self) {
        if let Some(found) = find_dota2_dir() {
            let s = found.display().to_string();
            self.dota_dir = s.clone();
            self.push_log(format!("Found Dota 2: {s}"), LogLevel::Success);
        } else {
            self.push_log("Dota 2 folder not found automatically.", LogLevel::Muted);
        }
    }

    fn handle_auto(&mut self) {
        if self.is_working {
            return;
        }
        if let Some(found) = find_dota2_dir() {
            let s = found.display().to_string();
            self.dota_dir = s.clone();
            self.push_log(format!("Found Dota 2: {s}"), LogLevel::Success);
        } else {
            self.push_log("Dota 2 folder not found automatically.", LogLevel::Error);
            self.modal = Some(ModalKind::Info {
                title: "Not Found".to_string(),
                body: "Could not locate Dota 2 automatically. Use Browse instead.".to_string(),
            });
        }
    }

    fn handle_browse_dota(&mut self) {
        if self.is_working {
            return;
        }
        if let Some(folder) = pick_dota_folder(&self.dota_dir) {
            if !is_dota_directory(&folder) {
                self.modal = Some(ModalKind::Error {
                    title: "Invalid Folder".to_string(),
                    body: "The selected folder does not contain game/dota/pak01_dir.vpk."
                        .to_string(),
                });
                return;
            }
            let s = folder.display().to_string();
            self.dota_dir = s.clone();
            self.push_log(format!("Folder: {s}"), LogLevel::Success);
        }
    }

    fn handle_browse_vpk(&mut self) {
        if self.is_working {
            return;
        }
        if let Some(file) = pick_vpk_file(&self.mod_vpk, &self.dota_dir) {
            match resolve_vpk_directory_path(&file) {
                Ok(resolved) => {
                    let name = resolved
                        .file_name()
                        .and_then(|n| n.to_str())
                        .unwrap_or("pak01_dir.vpk")
                        .to_string();
                    self.mod_vpk = resolved.display().to_string();
                    self.push_log(format!("VPK: {name}"), LogLevel::Success);
                }
                Err(err) => {
                    self.modal = Some(ModalKind::Error {
                        title: "Invalid VPK File".to_string(),
                        body: err,
                    });
                }
            }
        }
    }

    fn request_start_update(&mut self) {
        let dota = PathBuf::from(self.dota_dir.trim());
        let mod_p = PathBuf::from(self.mod_vpk.trim());
        if !is_dota_directory(&dota) || !mod_p.is_file() {
            self.modal = Some(ModalKind::Error {
                title: "Missing Files".to_string(),
                body: "Select a valid Dota 2 folder and mod VPK file.".to_string(),
            });
            return;
        }
        if self.repair_matchmaking && is_dota_running() {
            self.modal = Some(ModalKind::Error {
                title: "Close Dota 2".to_string(),
                body: "Close Dota 2 before updating and fixing matchmaking.".to_string(),
            });
            return;
        }
        let name = mod_p
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("pak01_dir.vpk");
        let summary = format!(
            "Archive: {name}\nBackup: {}\nInstall: {}\nFix matchmaking: {}",
            if self.backup { "Yes" } else { "No" },
            if self.install_mod { "Yes" } else { "No" },
            if self.repair_matchmaking { "Yes" } else { "No" },
        );
        self.modal = Some(ModalKind::ConfirmUpdate { body: summary });
    }

    fn begin_worker(&mut self, ctx: &egui::Context) {
        let dota = PathBuf::from(self.dota_dir.trim());
        let mod_p = PathBuf::from(self.mod_vpk.trim());
        let backup = self.backup;
        let install_mod = self.install_mod;
        let repair_mm = self.repair_matchmaking;

        self.logs.clear();
        self.last_completed = None;
        self.is_working = true;
        self.step = 0;
        self.total_steps = if repair_mm { 9 } else { 5 };
        self.button_label = "Updating...".to_string();

        let (tx, rx) = mpsc::channel::<WorkerMsg>();
        self.rx = Some(rx);
        let ctx_clone = ctx.clone();

        thread::spawn(move || {
            let res = update_mod_vpk(&dota, &mod_p, backup, install_mod, |msg| {
                let _ = tx.send(WorkerMsg::Log(msg.to_string()));
                ctx_clone.request_repaint();
            });

            match res {
                Ok(update_res) => {
                    if repair_mm {
                        let mm_res = fix_matchmaking(
                            &dota,
                            DEFAULT_MOD_FOLDER,
                            true,
                            false,
                            |msg| {
                                let adjusted = adjust_mm_step(msg);
                                let _ = tx.send(WorkerMsg::Log(adjusted));
                                ctx_clone.request_repaint();
                            },
                        );
                        match mm_res {
                            Ok(_) => {
                                let _ = tx.send(WorkerMsg::Done(update_res, true));
                            }
                            Err(err) => {
                                let _ = tx.send(WorkerMsg::Error(err));
                            }
                        }
                    } else {
                        let _ = tx.send(WorkerMsg::Done(update_res, false));
                    }
                }
                Err(err) => {
                    let _ = tx.send(WorkerMsg::Error(err));
                }
            }
            ctx_clone.request_repaint();
        });
    }

    fn poll_worker(&mut self) {
        let mut finished = false;
        if let Some(rx) = &self.rx {
            while let Ok(msg) = rx.try_recv() {
                match msg {
                    WorkerMsg::Log(line) => {
                        if let Some((s, t)) = parse_progress(&line) {
                            self.step = s;
                            self.total_steps = if t == 5 && self.total_steps == 9 { 9 } else { t };
                        }
                        let level = if line.starts_with("DONE") {
                            LogLevel::Success
                        } else {
                            LogLevel::Normal
                        };
                        self.logs.push(LogLine { text: line, level });
                    }
                    WorkerMsg::Done(res, mm_fixed) => {
                        finished = true;
                        self.is_working = false;
                        self.total_steps = if mm_fixed { 9 } else { 5 };
                        self.step = self.total_steps;
                        self.button_label = "Update Again".to_string();
                        self.last_completed = Some(format!("Done · {} files.", res.files_written));

                        let fname = res
                            .output_path
                            .file_name()
                            .and_then(|s| s.to_str())
                            .unwrap_or("pak01_dir.vpk");
                        let mut details = format!(
                            "Updated {fname}.\n\nPatched: {}\nAdded: {}\nTotal files: {}",
                            res.merge.patched, res.merge.added, res.files_written
                        );
                        if let Some(bak) = res.backup_path {
                            if let Some(bname) = bak.file_name().and_then(|s| s.to_str()) {
                                details.push_str(&format!("\nBackup: {bname}"));
                            }
                        }
                        if let Some(inst) = res.install_path {
                            details.push_str(&format!("\nInstalled: {}", inst.display()));
                        }
                        if mm_fixed {
                            details.push_str("\nMatchmaking: Repaired");
                        }
                        self.modal = Some(ModalKind::Info {
                            title: "Update Complete".to_string(),
                            body: details,
                        });
                    }
                    WorkerMsg::Error(err) => {
                        finished = true;
                        self.is_working = false;
                        self.button_label = "Retry".to_string();
                        self.last_completed = Some("Error".to_string());
                        self.logs.push(LogLine {
                            text: format!("ERROR: {err}"),
                            level: LogLevel::Error,
                        });
                        self.modal = Some(ModalKind::Error {
                            title: "Update Failed".to_string(),
                            body: err,
                        });
                    }
                }
            }
        }
        if finished {
            self.rx = None;
        }
    }
}

fn parse_progress(line: &str) -> Option<(usize, usize)> {
    let rest = line.strip_prefix('[')?;
    let end = rest.find(']')?;
    let inside = &rest[..end];
    let (a, b) = inside.split_once('/')?;
    Some((a.parse().ok()?, b.parse().ok()?))
}

fn adjust_mm_step(line: &str) -> String {
    if let Some(rest) = line.strip_prefix('[') {
        if let Some(end) = rest.find(']') {
            if let Some((a, b)) = rest[..end].split_once('/') {
                if b == "4" {
                    if let Ok(n) = a.parse::<usize>() {
                        return format!("[{}/9]{}", n + 5, &rest[end + 1..]);
                    }
                }
            }
        }
    }
    line.to_string()
}

impl eframe::App for UpdaterApp {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        self.poll_worker();
        let ctx = ui.ctx().clone();

        egui::CentralPanel::default()
            .frame(
                egui::Frame::new()
                    .fill(BG)
                    .stroke(Stroke::new(1.0, CARD_BORDER))
                    .inner_margin(Margin::symmetric(14, 10)),
            )
            .show(ui, |ui| {
                render_titlebar(ui, &ctx, "Dota 2 Mod Updater");
                render_header(ui, "Dota 2 Mod Updater", "Update custom VPK mods for Dota 2");

                card_frame().show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    let (auto_clicked, browse_dota) = render_path_field(
                        ui,
                        "Dota 2 Folder",
                        &mut self.dota_dir,
                        true,
                    );
                    if auto_clicked {
                        self.handle_auto();
                    }
                    if browse_dota {
                        self.handle_browse_dota();
                    }

                    ui.add_space(6.0);
                    let (_, browse_vpk) =
                        render_path_field(ui, "Mod VPK File", &mut self.mod_vpk, false);
                    if browse_vpk {
                        self.handle_browse_vpk();
                    }
                });

                ui.add_space(8.0);
                card_frame().show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    ui.add_enabled_ui(!self.is_working, |ui| {
                        ui.checkbox(&mut self.backup, RichText::new("Backup (.bak)").size(12.0).color(TEXT));
                        ui.checkbox(&mut self.install_mod, RichText::new("Install to Dota 2").size(12.0).color(TEXT));
                        ui.checkbox(&mut self.repair_matchmaking, RichText::new("Fix matchmaking").size(12.0).color(TEXT));
                    });
                });

                ui.add_space(8.0);
                let dota_ready = is_dota_directory(Path::new(self.dota_dir.trim()));
                let mod_ready = !self.mod_vpk.trim().is_empty() && Path::new(self.mod_vpk.trim()).is_file();

                let (kind, status_msg) = if self.is_working {
                    (NoticeKind::Working, "Updating VPK...")
                } else if let Some(done) = &self.last_completed {
                    if done == "Error" {
                        (NoticeKind::Error, "Update failed.")
                    } else {
                        (NoticeKind::Ready, done.as_str())
                    }
                } else if dota_ready && mod_ready {
                    (NoticeKind::Ready, "Ready to update.")
                } else if dota_ready {
                    (NoticeKind::Ready, "Select a mod VPK file.")
                } else {
                    (NoticeKind::Warning, "Select a Dota 2 folder.")
                };

                let count_label = format!("{}/{}", self.step, self.total_steps);
                render_status_banner(ui, kind, status_msg, Some(&count_label));

                ui.add_space(3.0);
                let frac = if self.total_steps > 0 {
                    (self.step as f32 / self.total_steps as f32).clamp(0.0, 1.0)
                } else {
                    0.0
                };
                let bar_fill = if frac > 0.0 { ACCENT } else { Color32::TRANSPARENT };
                ui.add(
                    egui::ProgressBar::new(frac)
                        .desired_height(4.0)
                        .desired_width(ui.available_width())
                        .fill(bar_fill),
                );

                ui.add_space(7.0);
                let can_update = !self.is_working && dota_ready && mod_ready;
                let btn_fill = if can_update { ACCENT } else { ACCENT_DISABLED };
                let btn_fg = if can_update { Color32::WHITE } else { DISABLED_TEXT };
                let update_btn = egui::Button::new(
                    RichText::new(&self.button_label).size(12.5).strong().color(btn_fg),
                )
                .fill(btn_fill)
                .stroke(Stroke::NONE);
                if ui
                    .add_enabled_ui(can_update, |ui| {
                        ui.add_sized([ui.available_width(), 34.0], update_btn)
                    })
                    .inner
                    .clicked()
                {
                    self.request_start_update();
                }

                ui.add_space(8.0);
                card_frame().show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("Log").size(11.0).strong().color(MUTED));
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            let clr = egui::Button::new(RichText::new("Clear").size(11.0).color(MUTED))
                                .fill(Color32::TRANSPARENT)
                                .stroke(Stroke::NONE);
                            if ui.add(clr).clicked() {
                                self.logs.clear();
                            }
                        });
                    });

                    egui::Frame::new()
                        .fill(CONSOLE_BG)
                        .stroke(Stroke::new(1.0, CARD_BORDER))
                        .corner_radius(CornerRadius::same(6))
                        .inner_margin(Margin::same(7))
                        .show(ui, |ui| {
                            let h = (ui.available_height() - 18.0).clamp(64.0, 120.0);
                            ui.set_min_size(Vec2::new(ui.available_width(), h));
                            egui::ScrollArea::vertical()
                                .max_height(h)
                                .stick_to_bottom(true)
                                .show(ui, |ui| {
                                    ui.set_width(ui.available_width());
                                    for line in &self.logs {
                                        let color = match line.level {
                                            LogLevel::Normal => MUTED,
                                            LogLevel::Muted => SUBTLE,
                                            LogLevel::Success => SUCCESS,
                                            LogLevel::Error => ERROR,
                                        };
                                        ui.label(
                                            RichText::new(&line.text)
                                                .monospace()
                                                .size(10.5)
                                                .color(color),
                                        );
                                    }
                                });
                        });
                });
            });

        if let Some(modal) = self.modal.clone() {
            render_modal(&ctx, modal, |action| {
                self.modal = None;
                if action {
                    self.begin_worker(&ctx);
                }
            });
        }
    }
}

// -----------------------------------------------------------------------------
// PORTRAIT FIX MATCHMAKING APP (360x390)
// -----------------------------------------------------------------------------
pub struct FixMatchmakingApp {
    dota_dir: String,
    cached_for: Option<String>,
    cached_status: Option<MatchmakingStatus>,
    modal: Option<ModalKind>,
}

impl FixMatchmakingApp {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        apply_theme(&cc.egui_ctx);
        let mut app = Self {
            dota_dir: String::new(),
            cached_for: None,
            cached_status: None,
            modal: None,
        };
        if let Some(found) = find_dota2_dir() {
            app.dota_dir = found.display().to_string();
        }
        app.refresh_status(true);
        app
    }

    fn refresh_status(&mut self, force: bool) {
        let trimmed = self.dota_dir.trim().to_string();
        if !force && self.cached_for.as_deref() == Some(trimmed.as_str()) {
            return;
        }
        self.cached_for = Some(trimmed.clone());
        let path = Path::new(&trimmed);
        if is_dota_directory(path) {
            self.cached_status = inspect_matchmaking_state(path, None).ok();
        } else {
            self.cached_status = None;
        }
    }

    fn execute_fix(&mut self, force_close: bool) {
        let dota = PathBuf::from(self.dota_dir.trim());
        if !is_dota_directory(&dota) {
            return;
        }
        if !force_close && is_dota_running() {
            self.modal = Some(ModalKind::ConfirmCloseDotaFix);
            return;
        }
        let folder = detect_mod_folder(&dota);
        match fix_matchmaking(&dota, &folder, true, force_close, |_| {}) {
            Ok(res) => {
                self.refresh_status(true);
                self.modal = Some(ModalKind::Info {
                    title: "Matchmaking Fixed".to_string(),
                    body: format!(
                        "Mod: {}\nSHA1: {}\nCRC: {}",
                        res.mod_folder, res.branch_hashes.sha1, res.branch_hashes.crc32
                    ),
                });
            }
            Err(err) => {
                self.refresh_status(true);
                self.modal = Some(ModalKind::Error {
                    title: "Fix Failed".to_string(),
                    body: err,
                });
            }
        }
    }

    fn execute_restore(&mut self, force_close: bool) {
        let dota = PathBuf::from(self.dota_dir.trim());
        if !is_dota_directory(&dota) {
            return;
        }
        if !force_close && is_dota_running() {
            self.modal = Some(ModalKind::ConfirmCloseDotaRestore);
            return;
        }
        match restore_vanilla_matchmaking(&dota, None, force_close, |_| {}) {
            Ok(res) => {
                self.refresh_status(true);
                self.modal = Some(ModalKind::Info {
                    title: "Vanilla Restored".to_string(),
                    body: format!(
                        "Restored Valve matchmaking config.\nSHA1: {}\nCRC: {}",
                        res.branch_hashes.sha1, res.branch_hashes.crc32
                    ),
                });
            }
            Err(err) => {
                self.refresh_status(true);
                self.modal = Some(ModalKind::Error {
                    title: "Restore Failed".to_string(),
                    body: err,
                });
            }
        }
    }
}

impl eframe::App for FixMatchmakingApp {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        self.refresh_status(false);
        let ctx = ui.ctx().clone();

        egui::CentralPanel::default()
            .frame(
                egui::Frame::new()
                    .fill(BG)
                    .stroke(Stroke::new(1.0, CARD_BORDER))
                    .inner_margin(Margin::symmetric(14, 10)),
            )
            .show(ui, |ui| {
                render_titlebar(ui, &ctx, "Fix Matchmaking");
                render_header(
                    ui,
                    "Fix Matchmaking",
                    "Mount mod paths and update signatures",
                );

                card_frame().show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    let (auto_clicked, browse_clicked) =
                        render_path_field(ui, "Dota 2 Folder", &mut self.dota_dir, true);
                    if auto_clicked {
                        if let Some(found) = find_dota2_dir() {
                            self.dota_dir = found.display().to_string();
                            self.refresh_status(true);
                        }
                    }
                    if browse_clicked {
                        if let Some(folder) = pick_dota_folder(&self.dota_dir) {
                            if is_dota_directory(&folder) {
                                self.dota_dir = folder.display().to_string();
                                self.refresh_status(true);
                            } else {
                                self.modal = Some(ModalKind::Error {
                                    title: "Invalid Folder".to_string(),
                                    body: "The selected folder does not contain game/dota/pak01_dir.vpk."
                                        .to_string(),
                                });
                            }
                        }
                    }
                });

                ui.add_space(8.0);
                let mut can_act = false;
                card_frame().show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    ui.set_min_height(96.0);
                    ui.label(RichText::new("Status").size(11.0).strong().color(MUTED));
                    ui.add_space(4.0);

                    if let Some(st) = &self.cached_status {
                        can_act = true;
                        let kind = if st.healthy_for_matchmaking {
                            NoticeKind::Ready
                        } else {
                            NoticeKind::Warning
                        };
                        render_status_banner(ui, kind, &st.summary, None);
                        ui.add_space(6.0);
                        let sig_note = if st.signatures_exists {
                            "Signatures: Ready"
                        } else {
                            "Signatures: Not needed"
                        };
                        ui.label(
                            RichText::new(format!("Mod: {}\n{sig_note}", st.mod_folder))
                                .monospace()
                                .size(11.0)
                                .color(MUTED),
                        );
                    } else {
                        render_status_banner(ui, NoticeKind::Warning, "Select a Dota 2 folder.", None);
                    }
                });

                ui.add_space(10.0);
                let fix_fill = if can_act { ACCENT } else { ACCENT_DISABLED };
                let fix_fg = if can_act { Color32::WHITE } else { DISABLED_TEXT };
                let fix_btn = egui::Button::new(
                    RichText::new("Fix Matchmaking").size(12.5).strong().color(fix_fg),
                )
                .fill(fix_fill)
                .stroke(Stroke::NONE);
                if ui
                    .add_enabled_ui(can_act, |ui| {
                        ui.add_sized([ui.available_width(), 34.0], fix_btn)
                    })
                    .inner
                    .clicked()
                {
                    self.execute_fix(false);
                }

                ui.add_space(6.0);
                let restore_fg = if can_act { TEXT } else { DISABLED_TEXT };
                let restore_btn = egui::Button::new(
                    RichText::new("Restore Vanilla").size(11.5).strong().color(restore_fg),
                )
                .fill(if can_act { BTN_NEUTRAL } else { CARD })
                .stroke(Stroke::new(1.0, CARD_BORDER));
                if ui
                    .add_enabled_ui(can_act, |ui| {
                        ui.add_sized([ui.available_width(), 30.0], restore_btn)
                    })
                    .inner
                    .clicked()
                {
                    self.execute_restore(false);
                }
            });

        if let Some(modal) = self.modal.clone() {
            let is_fix_close = matches!(modal, ModalKind::ConfirmCloseDotaFix);
            let is_restore_close = matches!(modal, ModalKind::ConfirmCloseDotaRestore);
            render_modal(&ctx, modal, |confirmed| {
                self.modal = None;
                if confirmed {
                    if is_fix_close {
                        self.execute_fix(true);
                    } else if is_restore_close {
                        self.execute_restore(true);
                    }
                }
            });
        }
    }
}

fn render_modal(ctx: &egui::Context, modal: ModalKind, mut on_close: impl FnMut(bool)) {
    let (title, body, is_confirm, accent_color) = match modal {
        ModalKind::Info { title, body } => (title, body, false, SUCCESS),
        ModalKind::Error { title, body } => (title, body, false, ERROR),
        ModalKind::ConfirmUpdate { body } => ("Confirm Update".to_string(), body, true, ACCENT),
        ModalKind::ConfirmCloseDotaFix | ModalKind::ConfirmCloseDotaRestore => (
            "Dota 2 Running".to_string(),
            "Dota 2 must be closed first.\nClose Dota 2 now?".to_string(),
            true,
            WARNING,
        ),
    };

    egui::Area::new(egui::Id::unique("modal_backdrop"))
        .fixed_pos(egui::Pos2::ZERO)
        .order(egui::Order::Foreground)
        .show(ctx, |ui| {
            let rect = ctx.content_rect();
            ui.painter()
                .rect_filled(rect, 0.0, Color32::from_black_alpha(150));
        });

    egui::Window::new(&title)
        .collapsible(false)
        .resizable(false)
        .anchor(egui::Align2::CENTER_CENTER, Vec2::ZERO)
        .fixed_size(Vec2::new(300.0, 10.0))
        .order(egui::Order::Foreground)
        .frame(
            egui::Frame::new()
                .fill(CARD)
                .stroke(Stroke::new(1.0, CARD_BORDER))
                .corner_radius(CornerRadius::same(10))
                .inner_margin(Margin::same(14)),
        )
        .show(ctx, |ui| {
            ui.label(RichText::new(&title).size(13.5).strong().color(accent_color));
            ui.add_space(6.0);
            ui.label(RichText::new(&body).size(11.5).color(TEXT));
            ui.add_space(12.0);
            ui.horizontal(|ui| {
                if is_confirm {
                    if ui
                        .add(
                            egui::Button::new(RichText::new("Continue").size(11.5).strong().color(Color32::WHITE))
                                .fill(ACCENT)
                                .stroke(Stroke::NONE)
                                .min_size(Vec2::new(90.0, 28.0)),
                        )
                        .clicked()
                    {
                        on_close(true);
                    }
                    if ui
                        .add(
                            egui::Button::new(RichText::new("Cancel").size(11.5).color(TEXT))
                                .fill(BTN_NEUTRAL)
                                .min_size(Vec2::new(80.0, 28.0)),
                        )
                        .clicked()
                    {
                        on_close(false);
                    }
                } else if ui
                    .add(
                        egui::Button::new(RichText::new("OK").size(11.5).strong().color(TEXT))
                            .fill(BTN_NEUTRAL)
                            .min_size(Vec2::new(80.0, 28.0)),
                    )
                    .clicked()
                {
                    on_close(false);
                }
            });
        });
}
