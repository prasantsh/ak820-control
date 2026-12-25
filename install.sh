#!/bin/sh
# Install AK820 Control for the current user (udev rule needs sudo once).
set -e
here=$(cd "$(dirname "$0")" && pwd)
dest="$HOME/.local/share/ak820ctl"

mkdir -p "$dest" "$HOME/.local/bin" "$HOME/.local/share/applications"
install -m 755 "$here/ak820ctl.py" "$here/ak820fx.py" "$here/ak820-gui.py" "$dest/"
mkdir -p "$dest/assets/styles"
install -m 644 "$here"/assets/*.* "$dest/assets/"
install -m 644 "$here"/assets/styles/* "$dest/assets/styles/"
ln -sf "$dest/ak820ctl.py" "$HOME/.local/bin/ak820ctl"
ln -sf "$dest/ak820-gui.py" "$HOME/.local/bin/ak820-gui"

cat > "$HOME/.local/share/applications/io.github.ak820ctl.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=AK820 Control
Comment=Lighting control for the AJAZZ AK820 MAX keyboard
Exec=$dest/ak820-gui.py
Icon=$dest/assets/logo-mark.png
Categories=Settings;HardwareSettings;
Keywords=keyboard;rgb;ajazz;lighting;
StartupNotify=true
DESKTOP
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

if ! cmp -s "$here/70-ajazz-ak820.rules" /etc/udev/rules.d/70-ajazz-ak820.rules; then
    echo "Installing udev rule (needs sudo)…"
    sudo install -m 644 "$here/70-ajazz-ak820.rules" /etc/udev/rules.d/
    sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=hidraw
fi
echo "Done. Launch \"AK820 Control\" from the app menu, or run: ak820-gui"
