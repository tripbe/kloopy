#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOME}/.local/share/applications"
BIN_DIR="${HOME}/.local/bin"

mkdir -p "$APP_DIR" "$BIN_DIR"
chmod +x "$SCRIPT_DIR/ploopy-aplus-config"
ln -sf "$SCRIPT_DIR/ploopy-aplus-config" "$BIN_DIR/ploopy-aplus-config"

cat > "$APP_DIR/ploopy-aplus-config.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Ploopy A+ Configurator
GenericName=Trackball Configurator
Comment=Configure Ploopy A+ Trackball layers, KDE shortcuts, and profiles over VIA HID
Exec=$SCRIPT_DIR/ploopy-aplus-config
Icon=input-mouse
Terminal=false
Categories=Settings;HardwareSettings;Qt;KDE;
Keywords=ploopy;trackball;qmk;via;mouse;kde;
EOF

echo "Installed:"
echo "  Binary symlink: $BIN_DIR/ploopy-aplus-config"
echo "  KDE launcher:   $APP_DIR/ploopy-aplus-config.desktop"
