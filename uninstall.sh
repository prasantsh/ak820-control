#!/bin/sh
rm -rf "$HOME/.local/share/ak820ctl" "$HOME/.local/bin/ak820ctl" "$HOME/.local/bin/ak820-gui" \
       "$HOME/.local/share/applications/io.github.ak820ctl.desktop"
echo "Removed. Settings remain in ~/.config/ak820ctl; udev rule: sudo rm /etc/udev/rules.d/70-ajazz-ak820.rules"
