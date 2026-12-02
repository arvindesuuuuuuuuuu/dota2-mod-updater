#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DIST_DIR="$ROOT_DIR/dist"
BUILD_DIR="$ROOT_DIR/build/linux"
VENV_DIR="$ROOT_DIR/.venv"

VERSION="$(python3 -c '
import tomllib
from pathlib import Path
data = tomllib.loads((Path("pyproject.toml")).read_text(encoding="utf-8"))
print(data["project"]["version"])
')"
ARCH="$(dpkg --print-architecture 2>/dev/null || uname -m)"

echo "==> Running unit tests..."
PYTHONPATH="$ROOT_DIR/src" python3 -m unittest discover -s "$ROOT_DIR/tests" -v

rm -rf "$BUILD_DIR"
mkdir -p "$DIST_DIR" "$BUILD_DIR"

# 1. Build standalone PyInstaller binary & portable tar.gz bundle
echo "==> Building standalone Linux binary (PyInstaller)..."
if [[ ! -x "$VENV_DIR/bin/pyinstaller" ]]; then
    python3 -m venv "$VENV_DIR"
    "$VENV_DIR/bin/pip" install --quiet --upgrade pip
    "$VENV_DIR/bin/pip" install --quiet "pyinstaller>=6.0"
fi

"$VENV_DIR/bin/pyinstaller" --noconfirm --clean --onefile --windowed \
    --name dota2-mod-updater \
    --paths "$ROOT_DIR/src" \
    --distpath "$DIST_DIR" \
    --workpath "$BUILD_DIR/pyinstaller" \
    --specpath "$BUILD_DIR" \
    "$ROOT_DIR/run_dota2_mod_updater.py"

BUNDLE_NAME="dota2-mod-updater-v${VERSION}-linux-$(uname -m)"
BUNDLE_DIR="$BUILD_DIR/$BUNDLE_NAME"
mkdir -p "$BUNDLE_DIR/assets"
cp -f "$DIST_DIR/dota2-mod-updater" "$BUNDLE_DIR/dota2-mod-updater"
chmod 755 "$BUNDLE_DIR/dota2-mod-updater"
cp -f "$ROOT_DIR/assets/"*.svg "$BUNDLE_DIR/assets/"
cp -f "$ROOT_DIR/README.md" "$BUNDLE_DIR/README.md"

cat > "$BUNDLE_DIR/install.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

BIN_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
DESKTOP_DIR="$(command -v xdg-user-dir >/dev/null 2>&1 && xdg-user-dir DESKTOP || echo "$HOME/Desktop")"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f \
        "$APPS_DIR/dota2-mod-updater.desktop" \
        "$APPS_DIR/dota2-fix-matchmaking.desktop" \
        "$DESKTOP_DIR/dota2-mod-updater.desktop" \
        "$DESKTOP_DIR/dota2-fix-matchmaking.desktop" \
        "$ICONS_DIR/dota2-mod-updater.svg" \
        "$ICONS_DIR/dota2-fix-matchmaking.svg"
    exit 0
fi

mkdir -p "$APPS_DIR" "$ICONS_DIR" "$DESKTOP_DIR"
cp -f "$BIN_DIR/assets/dota2-mod-updater.svg" "$ICONS_DIR/dota2-mod-updater.svg"
cp -f "$BIN_DIR/assets/dota2-fix-matchmaking.svg" "$ICONS_DIR/dota2-fix-matchmaking.svg"

for entry in \
    "dota2-mod-updater.desktop|Dota 2 Mod Updater|Update custom Dota 2 VPK mod archives|$BIN_DIR/dota2-mod-updater|dota2-mod-updater" \
    "dota2-fix-matchmaking.desktop|Fix Matchmaking|Repair Dota 2 mod search paths and signatures|$BIN_DIR/dota2-mod-updater --fix-matchmaking|dota2-fix-matchmaking"; do
    IFS='|' read -r file name comment exec_cmd icon <<< "$entry"
    cat > "$APPS_DIR/$file" <<DESKTOP
[Desktop Entry]
Version=1.0
Type=Application
Name=$name
Comment=$comment
Exec=$exec_cmd
Path=$BIN_DIR
Icon=$icon
Terminal=false
Categories=Utility;
StartupNotify=true
DESKTOP
    chmod 755 "$APPS_DIR/$file"
    cp -f "$APPS_DIR/$file" "$DESKTOP_DIR/$file"
    chmod 755 "$DESKTOP_DIR/$file"
    if command -v gio >/dev/null 2>&1; then
        gio set "$DESKTOP_DIR/$file" metadata::trusted true >/dev/null 2>&1 || true
    fi
done

echo "Installed Linux standalone shortcuts for Dota 2 Mod Updater & Fix Matchmaking."
EOF
chmod 755 "$BUNDLE_DIR/install.sh"

TAR_PATH="$DIST_DIR/${BUNDLE_NAME}.tar.gz"
tar -C "$BUILD_DIR" -czf "$TAR_PATH" "$BUNDLE_NAME"

# 2. Build Debian/Ubuntu .deb package
echo "==> Building Debian/Ubuntu .deb package..."
DEB_STAGE="$BUILD_DIR/deb"
mkdir -p \
    "$DEB_STAGE/DEBIAN" \
    "$DEB_STAGE/opt/dota2-mod-updater/src" \
    "$DEB_STAGE/usr/bin" \
    "$DEB_STAGE/usr/share/applications" \
    "$DEB_STAGE/usr/share/icons/hicolor/scalable/apps"

cp -r "$ROOT_DIR/src/dota2_mod_updater" "$DEB_STAGE/opt/dota2-mod-updater/src/"
find "$DEB_STAGE/opt/dota2-mod-updater" -type d -name "__pycache__" -exec rm -rf {} +
cp -f "$ROOT_DIR/run_dota2_mod_updater.py" "$DEB_STAGE/opt/dota2-mod-updater/run_dota2_mod_updater.py"
cp -f "$ROOT_DIR/assets/"*.svg "$DEB_STAGE/usr/share/icons/hicolor/scalable/apps/"

cat > "$DEB_STAGE/usr/bin/dota2-mod-updater" <<'EOF'
#!/usr/bin/env bash
exec env PYTHONPATH="/opt/dota2-mod-updater/src" python3 /opt/dota2-mod-updater/run_dota2_mod_updater.py "$@"
EOF
cat > "$DEB_STAGE/usr/bin/dota2-fix-matchmaking" <<'EOF'
#!/usr/bin/env bash
exec env PYTHONPATH="/opt/dota2-mod-updater/src" python3 /opt/dota2-mod-updater/run_dota2_mod_updater.py --fix-matchmaking "$@"
EOF
chmod 755 "$DEB_STAGE/usr/bin/dota2-mod-updater" "$DEB_STAGE/usr/bin/dota2-fix-matchmaking"

cat > "$DEB_STAGE/usr/share/applications/dota2-mod-updater.desktop" <<'EOF'
[Desktop Entry]
Version=1.0
Type=Application
Name=Dota 2 Mod Updater
Comment=Update custom Dota 2 VPK mod archives
Exec=/usr/bin/dota2-mod-updater
Icon=dota2-mod-updater
Terminal=false
Categories=Utility;
StartupNotify=true
EOF
cat > "$DEB_STAGE/usr/share/applications/dota2-fix-matchmaking.desktop" <<'EOF'
[Desktop Entry]
Version=1.0
Type=Application
Name=Fix Matchmaking
Comment=Repair Dota 2 mod search paths and signatures
Exec=/usr/bin/dota2-fix-matchmaking
Icon=dota2-fix-matchmaking
Terminal=false
Categories=Utility;
StartupNotify=true
EOF
chmod 644 "$DEB_STAGE/usr/share/applications/"*.desktop

cat > "$DEB_STAGE/DEBIAN/control" <<EOF
Package: dota2-mod-updater
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.11), python3-tk
Maintainer: arvindesuuuuuuuuuu
Description: Update custom Dota 2 VPK mod archives and repair local matchmaking
 Desktop utility for updating custom Dota 2 VPK archives against current
 game files and repairing local matchmaking search paths and signatures.
EOF

DEB_PATH="$DIST_DIR/dota2-mod-updater_${VERSION}_all.deb"
dpkg-deb --build --root-owner-group "$DEB_STAGE" "$DEB_PATH"

echo "==> Release artifacts ready:"
ls -lh "$TAR_PATH" "$DEB_PATH" "$DIST_DIR/dota2-mod-updater"
