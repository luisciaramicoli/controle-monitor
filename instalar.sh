#!/usr/bin/env bash
# Instala o Controle do Monitor para o usuário atual e cria o atalho no menu.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
mkdir -p "$BIN" "$APPS"
install -m 755 "$DIR/controle_monitor.py" "$BIN/controle-monitor"
cat > "$APPS/io.github.luis.ControleMonitor.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Controle do Monitor
Comment=Brilho, contraste e cor do monitor externo e do notebook
Exec="$BIN/controle-monitor"
Icon=video-display
Terminal=false
Categories=Settings;HardwareSettings;
Keywords=brilho;contraste;cor;monitor;ddc;
EOF
command -v ddcutil >/dev/null || echo "Aviso: instale o ddcutil para controlar o monitor externo."
echo "Pronto. Abra \"Controle do Monitor\" no menu de aplicativos."
