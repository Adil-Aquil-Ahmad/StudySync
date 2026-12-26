; electron-builder NSIS hooks.
; Registers a per-user scheduled task that starts StudySync in watchdog mode at sign-in
; and every minute after. If StudySync is already running, the extra copy exits at once;
; if it was closed or killed while today's study is not done, it takes the screen back.

!macro customInstall
  nsExec::ExecToLog 'schtasks /Create /F /TN "StudySync Watchdog" /SC MINUTE /MO 1 /TR "\"$INSTDIR\StudySync.exe\" --watchdog"'
  nsExec::ExecToLog 'schtasks /Create /F /TN "StudySync At Sign-in" /SC ONLOGON /TR "\"$INSTDIR\StudySync.exe\""'
!macroend

!macro customUnInstall
  nsExec::ExecToLog 'schtasks /Delete /F /TN "StudySync Watchdog"'
  nsExec::ExecToLog 'schtasks /Delete /F /TN "StudySync At Sign-in"'
!macroend
