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
#   3. Boot menu: removes "Recovery mode" (a root shell with no password) and puts a
#      password on editing boot entries. Normal start-up still needs no password.
#   4. Makes sure the StudySync guard service is running.
set -euo pipefail

STUDENT="${1:-}"
MODE="${2:-}"
XORG_CONF=/etc/X11/xorg.conf.d/90-studysync.conf
GRUB_PASSWORD_SCRIPT=/etc/grub.d/42_studysync
GRUB_LINUX=/etc/grub.d/10_linux
GRUB_DEFAULTS=/etc/default/grub
GRUB_MARK="# Added by StudySync strict mode"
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
  if [ -f "$GRUB_PASSWORD_SCRIPT" ] || grep -q "$GRUB_MARK" "$GRUB_DEFAULTS" 2>/dev/null; then
    rm -f "$GRUB_PASSWORD_SCRIPT"
    sed -i "/$GRUB_MARK/,+1d" "$GRUB_DEFAULTS"
    sed -i 's/ --unrestricted"$/"/' "$GRUB_LINUX"
    update-grub
    echo "Boot menu is back to normal (Recovery mode, no password)."
  fi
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

# --- 3. Boot menu -------------------------------------------------------------------
# Normal entries get --unrestricted, so the computer still starts without a password;
# only editing an entry or opening the GRUB console asks for it. The password script
# re-checks --unrestricted every time the boot menu is rebuilt and adds no password
# when it is missing (say a GRUB update replaced 10_linux), so this can never stop the
# computer from starting.
protect_boot_menu() {
  if [ ! -f "$GRUB_LINUX" ] || ! command -v grub-mkpasswd-pbkdf2 >/dev/null || ! command -v update-grub >/dev/null; then
    echo "No GRUB boot menu found; skipped the boot-menu password."
    return
  fi
  if [ -f "$GRUB_PASSWORD_SCRIPT" ]; then
    echo "The boot menu already has a password."
  else
    local p1 p2 hash
    echo "Choose a boot-menu password. It is needed only to change how the computer starts,"
    echo "never for normal start-up. Keep it with the parent PIN."
    read -rsp "Boot-menu password: " p1; echo
    read -rsp "Repeat it: " p2; echo
    if [ "$p1" != "$p2" ] || [ "${#p1}" -lt 4 ]; then
      echo "The passwords did not match or were shorter than 4 characters; boot menu left as it was."
      return
    fi
    hash=$(printf '%s\n%s\n' "$p1" "$p1" | grub-mkpasswd-pbkdf2 | sed -n 's/.* \(grub\.pbkdf2\.[^ ]*\)$/\1/p')
    if [ -z "$hash" ]; then
      echo "Could not make the boot-menu password; boot menu left as it was."
      return
    fi
    cat > "$GRUB_PASSWORD_SCRIPT" <<SCRIPT
#!/bin/sh
$GRUB_MARK. Remove with: strict-mode.sh <student> --undo
# Only add the password while normal entries are --unrestricted, so start-up never asks.
grep -q -- '--unrestricted' $GRUB_LINUX || exit 0
cat <<'GRUB'
set superusers="parent"
password_pbkdf2 parent $hash
GRUB
SCRIPT
    chmod 755 "$GRUB_PASSWORD_SCRIPT"
  fi
  if ! grep -q -- '--unrestricted' "$GRUB_LINUX"; then
    sed -i 's/^\(CLASS="--class gnu-linux --class gnu --class os\)"$/\1 --unrestricted"/' "$GRUB_LINUX"
  fi
  if ! grep -q -- '--unrestricted' "$GRUB_LINUX"; then
    echo "This GRUB version looks different from usual; skipped the boot-menu password."
    rm -f "$GRUB_PASSWORD_SCRIPT"
    return
  fi
  if ! grep -q "$GRUB_MARK" "$GRUB_DEFAULTS"; then
    sed -i '/^GRUB_DISABLE_RECOVERY=/d' "$GRUB_DEFAULTS"
    printf '%s\nGRUB_DISABLE_RECOVERY="true"\n' "$GRUB_MARK" >> "$GRUB_DEFAULTS"
  fi
  update-grub
  echo "Boot menu: Recovery mode removed, and changing boot entries needs the password (user name: parent)."
}
protect_boot_menu

# --- 4. Guard service -----------------------------------------------------------------
if command -v systemctl >/dev/null 2>&1 && [ -f /etc/systemd/system/studysync-guard.service ]; then
  systemctl enable --now studysync-guard.service >/dev/null 2>&1 && echo "StudySync guard service is running."
fi
echo "Done. Restart the computer to finish."
