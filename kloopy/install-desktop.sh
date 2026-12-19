#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOME}/.local/share/applications"
BIN_DIR="${HOME}/.local/bin"

mkdir -p "$APP_DIR" "$BIN_DIR"
chmod +x "$SCRIPT_DIR/bin/kloopy"
ln -sf "$SCRIPT_DIR/bin/kloopy" "$BIN_DIR/kloopy"

cat > "$APP_DIR/kloopy.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Kloopy
GenericName=Ploopy Trackball Configurator
Comment=Configure Ploopy trackballs (A+, Nano 2, Adept): buttons, macros, KDE shortcuts, profiles and custom firmware
Exec="$SCRIPT_DIR/bin/kloopy"
Icon=input-mouse
Terminal=false
Categories=Settings;HardwareSettings;Qt;KDE;
Keywords=kloopy;ploopy;trackball;qmk;via;mouse;kde;macro;
EOF

echo "Installed:"
echo "  Binary symlink: $BIN_DIR/kloopy"
echo "  KDE launcher:   $APP_DIR/kloopy.desktop"
