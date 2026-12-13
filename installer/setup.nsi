Unicode true
Name "EaseView"
OutFile "..\dist\EaseView_${VERSION}_x64-setup.exe"
RequestExecutionLevel admin
Icon "..\app_icon.ico"
SetCompress off
Page instfiles
Section
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "/oname=EaseView.msi" "..\dist\EaseView_${VERSION}_x64_en-US.msi"
  StrCpy $0 "/passive"
  IfSilent 0 +2
  StrCpy $0 "/qn"
  ClearErrors
  ExecWait '"$SYSDIR\msiexec.exe" /i "$PLUGINSDIR\EaseView.msi" $0 /norestart' $1
  IfErrors 0 +2
  StrCpy $1 1603
  StrCmp $1 0 done
  StrCmp $1 3010 done
  MessageBox MB_ICONSTOP "EaseView setup failed with Windows Installer error $1." /SD IDOK
  done:
  SetErrorLevel $1
SectionEnd
