#!/bin/bash
# StudySync strict mode for Linux Mint. Run by a parent, with sudo:
#
#   sudo /opt/StudySync/resources/linux/strict-mode.sh <student-username>
#   sudo /opt/StudySync/resources/linux/strict-mode.sh <student-username> --undo
#
# What it does:
#   1. Takes the student's account out of the "sudo" group, so it cannot uninstall
#      StudySync or change system settings. Refuses if that would leave the computer
#      with no administrator at all.
#   2. Turns off Ctrl+Alt+F1..F6 (switching to a text console) and Ctrl+Alt+Backspace.
#      Takes effect after a restart.
set -euo pipefail

STUDENT="${1:-}"
MODE="${2:-}"
XORG_CONF=/etc/X11/xorg.conf.d/90-studysync.conf
MARKER=/var/lib/studysync/strict-mode-was-admin

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo." >&2; exit 1
fi
if [ -z "$STUDENT" ] || ! id "$STUDENT" >/dev/null 2>&1; then
  echo "Usage: sudo $0 <student-username> [--undo]" >&2; exit 1
fi

if [ "$MODE" = "--undo" ]; then
  if [ -f "$MARKER" ] && grep -qx "$STUDENT" "$MARKER"; then
    usermod -aG sudo "$STUDENT"
    sed -i "/^$STUDENT\$/d" "$MARKER"
    echo "Gave $STUDENT administrator rights back."
  fi
  rm -f "$XORG_CONF"
  echo "Console switching is back after a restart."
  exit 0
fi

if id -nG "$STUDENT" | tr ' ' '\n' | grep -qx sudo; then
  OTHER_ADMINS=$(getent group sudo | cut -d: -f4 | tr ',' '\n' | grep -vx "$STUDENT" | grep -c . || true)
  if [ "$OTHER_ADMINS" -eq 0 ]; then
    echo "Stopped: $STUDENT is the only administrator. Create a parent account with" >&2
    echo "administrator rights first, or nobody will be able to manage this computer." >&2
    exit 1
  fi
  mkdir -p "$(dirname "$MARKER")"
  echo "$STUDENT" >> "$MARKER"
  gpasswd -d "$STUDENT" sudo >/dev/null
  echo "Removed administrator rights from $STUDENT."
else
  echo "$STUDENT already has no administrator rights."
fi

mkdir -p "$(dirname "$XORG_CONF")"
cat > "$XORG_CONF" <<'CONF'
# Added by StudySync strict mode. Remove with: strict-mode.sh <student> --undo
Section "ServerFlags"
    Option "DontVTSwitch" "true"
    Option "DontZap" "true"
EndSection
CONF
echo "Console switching (Ctrl+Alt+F1..F6) is off after a restart."
echo "Done. Restart the computer to finish."
