#!/bin/bash
# Debian post-remove for StudySync: take away what after-install.sh added.
rm -f /usr/bin/studysync /etc/xdg/autostart/studysync-guard.desktop
exit 0
