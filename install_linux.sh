#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3 || true)}"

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

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f \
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

if [[ -z "$PYTHON_BIN" ]]; then
    echo "Error: python3 not found. Install python3 (>=3.11) and python3-tk." >&2
    exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys, tkinter; assert sys.version_info >= (3, 11)' >/dev/null 2>&1; then
    echo "Error: Python 3.11+ with tkinter is required." >&2
    echo "Ubuntu/Debian: sudo apt update && sudo apt install -y python3 python3-tk" >&2
    exit 1
fi

mkdir -p "$APPS_DIR" "$ICONS_DIR" "$DESKTOP_DIR"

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
Path=$APP_DIR
Icon=$icon
Terminal=false
Categories=Utility;
StartupNotify=true
EOF
    chmod 755 "$target"
}

UPDATER_EXEC="env PYTHONPATH=\"$APP_DIR/src\" \"$PYTHON_BIN\" \"$APP_DIR/run_dota2_mod_updater.py\""
FIXER_EXEC="env PYTHONPATH=\"$APP_DIR/src\" \"$PYTHON_BIN\" \"$APP_DIR/run_dota2_mod_updater.py\" --fix-matchmaking"

write_desktop \
    "$APPS_DIR/$UPDATER_DESKTOP" \
    "Dota 2 Mod Updater" \
    "Update custom Dota 2 VPK mod archives" \
    "$UPDATER_EXEC" \
    "$UPDATER_ICON"

write_desktop \
    "$APPS_DIR/$FIXER_DESKTOP" \
    "Fix Matchmaking" \
    "Repair Dota 2 mod search paths and signatures" \
    "$FIXER_EXEC" \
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

echo "Installed shortcuts:"
echo "  - $APPS_DIR/$UPDATER_DESKTOP"
echo "  - $APPS_DIR/$FIXER_DESKTOP"
echo "  - $DESKTOP_DIR/$UPDATER_DESKTOP"
echo "  - $DESKTOP_DIR/$FIXER_DESKTOP"
