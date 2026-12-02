#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
if command -v xdg-user-dir >/dev/null 2>&1; then
    DESKTOP_DIR="$(xdg-user-dir DESKTOP)"
else
    DESKTOP_DIR="$HOME/Desktop"
fi

UPDATER_DESKTOP="dota2-mod-updater.desktop"
FIXER_DESKTOP="dota2-fix-matchmaking.desktop"
UPDATER_ICON="dota2-mod-updater"
FIXER_ICON="dota2-fix-matchmaking"
INSTALLED_BIN="$BIN_DIR/dota2-mod-updater"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f \
        "$INSTALLED_BIN" \
        "$APPS_DIR/$UPDATER_DESKTOP" \
        "$APPS_DIR/$FIXER_DESKTOP" \
        "$DESKTOP_DIR/$UPDATER_DESKTOP" \
        "$DESKTOP_DIR/$FIXER_DESKTOP" \
        "$ICONS_DIR/$UPDATER_ICON.svg" \
        "$ICONS_DIR/$FIXER_ICON.svg"
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
    fi
    echo "Removed Dota 2 Mod Updater and Fix Matchmaking shortcuts."
    exit 0
fi

RELEASE_BIN="$APP_DIR/target/release/dota2-mod-updater"
if [[ ! -x "$RELEASE_BIN" ]] || [[ "${1:-}" == "--rebuild" ]]; then
    if ! command -v cargo >/dev/null 2>&1; then
        echo "Error: cargo not found and no prebuilt binary at $RELEASE_BIN." >&2
        exit 1
    fi
    echo "==> Building native Rust release binary..."
    cargo build --release --manifest-path "$APP_DIR/Cargo.toml"
fi

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICONS_DIR" "$DESKTOP_DIR"

cp -f "$RELEASE_BIN" "$INSTALLED_BIN"
chmod 755 "$INSTALLED_BIN"
cp -f "$APP_DIR/assets/$UPDATER_ICON.svg" "$ICONS_DIR/$UPDATER_ICON.svg"
cp -f "$APP_DIR/assets/$FIXER_ICON.svg" "$ICONS_DIR/$FIXER_ICON.svg"

write_desktop() {
    local target="$1"
    local name="$2"
    local comment="$3"
    local exec_cmd="$4"
    local icon="$5"

    cat > "$target" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=$name
Comment=$comment
Exec=$exec_cmd
Icon=$icon
Terminal=false
Categories=Utility;
StartupNotify=true
EOF
    chmod 755 "$target"
}

write_desktop \
    "$APPS_DIR/$UPDATER_DESKTOP" \
    "Dota 2 Mod Updater" \
    "Update custom Dota 2 VPK mod archives" \
    "\"$INSTALLED_BIN\"" \
    "$UPDATER_ICON"

write_desktop \
    "$APPS_DIR/$FIXER_DESKTOP" \
    "Fix Matchmaking" \
    "Repair Dota 2 mod search paths and signatures" \
    "\"$INSTALLED_BIN\" --fix-matchmaking" \
    "$FIXER_ICON"

cp -f "$APPS_DIR/$UPDATER_DESKTOP" "$DESKTOP_DIR/$UPDATER_DESKTOP"
cp -f "$APPS_DIR/$FIXER_DESKTOP" "$DESKTOP_DIR/$FIXER_DESKTOP"
chmod 755 "$DESKTOP_DIR/$UPDATER_DESKTOP" "$DESKTOP_DIR/$FIXER_DESKTOP"

if command -v gio >/dev/null 2>&1; then
    gio set "$DESKTOP_DIR/$UPDATER_DESKTOP" metadata::trusted true >/dev/null 2>&1 || true
    gio set "$DESKTOP_DIR/$FIXER_DESKTOP" metadata::trusted true >/dev/null 2>&1 || true
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Installed native Rust binary & shortcuts:"
echo "  - $INSTALLED_BIN"
echo "  - $APPS_DIR/$UPDATER_DESKTOP"
echo "  - $APPS_DIR/$FIXER_DESKTOP"
echo "  - $DESKTOP_DIR/$UPDATER_DESKTOP"
echo "  - $DESKTOP_DIR/$FIXER_DESKTOP"
