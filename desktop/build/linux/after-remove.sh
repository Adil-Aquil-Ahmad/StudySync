#!/bin/bash
# Debian post-remove for StudySync: take away what after-install.sh added. On an
# upgrade the new version's post-install puts everything back straight after.
rm -f /usr/bin/studysync /etc/xdg/autostart/studysync-guard.desktop
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
  if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    systemctl disable --now studysync-guard.service >/dev/null 2>&1 || true
  fi
  rm -f /etc/systemd/system/studysync-guard.service /usr/share/polkit-1/actions/org.studysync.lockctl.policy
  command -v systemctl >/dev/null 2>&1 && systemctl daemon-reload 2>/dev/null || true
fi
# The lock itself (/etc/studysync) is kept unless the package is purged.
[ "$1" = "purge" ] && rm -rf /etc/studysync /var/lib/studysync
exit 0
