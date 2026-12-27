#!/bin/bash
set -e

APP_NAME="py6530"
INSTALL_DIR="$HOME/.local/opt/$APP_NAME"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"

echo "Installing $APP_NAME ..."

# 1. Crea le cartelle utente necessarie
mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$DESKTOP_DIR"

# 2. Copia i file compilati (si assume che lo script sia nella stessa cartella dell'eseguibile)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
rm -rf "$INSTALL_DIR"/*
cp -r "$SCRIPT_DIR"/* "$INSTALL_DIR/"
rm -f "$INSTALL_DIR/install.sh"

# 3. Crea un collegamento simbolico per poterla lanciare anche da terminale
ln -sf "$INSTALL_DIR/$APP_NAME" "$BIN_DIR/$APP_NAME"

# 4. Crea il file .desktop per il menu delle applicazioni e la dock
cat <<EOF > "$DESKTOP_DIR/$APP_NAME.desktop"
[Desktop Entry]
Name=py6530
Comment=Applicazione py6530
Exec=$INSTALL_DIR/$APP_NAME
Icon=$INSTALL_DIR/_internal/assets/logo.png
Type=Application
Categories=Utility;
Terminal=false
EOF

chmod +x "$DESKTOP_DIR/$APP_NAME.desktop"
update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true

echo "Installation completed! Now you can start py6530 from your application menu."
