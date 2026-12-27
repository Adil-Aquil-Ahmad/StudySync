#!/bin/bash
# Debian post-install for StudySync. Replaces electron-builder's default script, so it
# repeats what that one does (command link, Chromium sandbox) and then installs the
# study lock: the lock helper with its polkit rule, and the guard service.
set -e
APP_DIR=/opt/StudySync
RES="$APP_DIR/resources/linux"

ln -sf "$APP_DIR/studysync" /usr/bin/studysync
# Chromium's sandbox helper must be setuid root or the app refuses to start.
if [ -f "$APP_DIR/chrome-sandbox" ]; then
  chown root:root "$APP_DIR/chrome-sandbox"
  chmod 4755 "$APP_DIR/chrome-sandbox"
fi

chown root:root "$RES"/*
chmod 755 "$RES/studysync-guard" "$RES/studysync-lockctl" "$RES/strict-mode.sh"
install -m 644 "$RES/org.studysync.lockctl.policy" /usr/share/polkit-1/actions/org.studysync.lockctl.policy
install -m 644 "$RES/studysync-guard.service" /etc/systemd/system/studysync-guard.service
mkdir -p /etc/studysync /var/lib/studysync
chmod 755 /etc/studysync /var/lib/studysync

# Earlier versions started the guard from autostart, where a student could switch it off.
rm -f /etc/xdg/autostart/studysync-guard.desktop
if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  systemctl daemon-reload
  systemctl enable studysync-guard.service >/dev/null 2>&1 || true
  systemctl restart studysync-guard.service || true
fi

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q || true
command -v update-mime-database >/dev/null 2>&1 && update-mime-database /usr/share/mime || true
exit 0
