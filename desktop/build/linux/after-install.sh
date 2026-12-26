#!/bin/bash
# Debian post-install for StudySync. Replaces electron-builder's default script, so it
# repeats what that one does (command link, Chromium sandbox) and then installs the
# sign-in guard for every account on this computer.
set -e
APP_DIR=/opt/StudySync

ln -sf "$APP_DIR/studysync" /usr/bin/studysync
# Chromium's sandbox helper must be setuid root or the app refuses to start.
if [ -f "$APP_DIR/chrome-sandbox" ]; then
  chown root:root "$APP_DIR/chrome-sandbox"
  chmod 4755 "$APP_DIR/chrome-sandbox"
fi

chmod 755 "$APP_DIR/resources/linux/studysync-guard" "$APP_DIR/resources/linux/strict-mode.sh"
install -m 644 "$APP_DIR/resources/linux/studysync-guard.desktop" /etc/xdg/autostart/studysync-guard.desktop

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q || true
command -v update-mime-database >/dev/null 2>&1 && update-mime-database /usr/share/mime || true
exit 0
