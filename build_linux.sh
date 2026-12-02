#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DIST_DIR="$ROOT_DIR/dist"
BUILD_DIR="$ROOT_DIR/build/linux"

VERSION="$(sed -n 's/^version = "\([^"]*\)"/\1/p' "$ROOT_DIR/Cargo.toml" | head -n 1)"
DEB_ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
UNAME_ARCH="$(uname -m)"

echo "==> Running Rust tests..."
cargo test --manifest-path "$ROOT_DIR/Cargo.toml"

echo "==> Building native Rust release binary..."
cargo build --release --manifest-path "$ROOT_DIR/Cargo.toml"
BIN_PATH="$ROOT_DIR/target/release/dota2-mod-updater"

rm -rf "$BUILD_DIR"
mkdir -p "$DIST_DIR" "$BUILD_DIR"

# 1. Portable tar.gz bundle
BUNDLE_NAME="dota2-mod-updater-v${VERSION}-linux-${UNAME_ARCH}"
BUNDLE_DIR="$BUILD_DIR/$BUNDLE_NAME"
mkdir -p "$BUNDLE_DIR/assets"
cp -f "$BIN_PATH" "$BUNDLE_DIR/dota2-mod-updater"
cp -f "$BIN_PATH" "$DIST_DIR/dota2-mod-updater"
chmod 755 "$BUNDLE_DIR/dota2-mod-updater" "$DIST_DIR/dota2-mod-updater"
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

# 2. Debian/Ubuntu .deb package
echo "==> Building Debian/Ubuntu .deb package..."
DEB_STAGE="$BUILD_DIR/deb"
mkdir -p \
    "$DEB_STAGE/DEBIAN" \
    "$DEB_STAGE/usr/bin" \
    "$DEB_STAGE/usr/share/applications" \
    "$DEB_STAGE/usr/share/icons/hicolor/scalable/apps"

cp -f "$BIN_PATH" "$DEB_STAGE/usr/bin/dota2-mod-updater"
cat > "$DEB_STAGE/usr/bin/dota2-fix-matchmaking" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/dota2-mod-updater --fix-matchmaking "$@"
EOF
chmod 755 "$DEB_STAGE/usr/bin/dota2-mod-updater" "$DEB_STAGE/usr/bin/dota2-fix-matchmaking"
cp -f "$ROOT_DIR/assets/"*.svg "$DEB_STAGE/usr/share/icons/hicolor/scalable/apps/"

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
Architecture: $DEB_ARCH
Depends: libgtk-3-0
Maintainer: arvindesuuuuuuuuuu
Description: Update custom Dota 2 VPK mod archives and repair local matchmaking
 Native Rust desktop utility for updating custom Dota 2 VPK archives
 against current game files and repairing local matchmaking config.
EOF

DEB_PATH="$DIST_DIR/dota2-mod-updater_${VERSION}_${DEB_ARCH}.deb"
dpkg-deb --build --root-owner-group "$DEB_STAGE" "$DEB_PATH"

echo "==> Release artifacts ready:"
ls -lh "$TAR_PATH" "$DEB_PATH" "$DIST_DIR/dota2-mod-updater"
