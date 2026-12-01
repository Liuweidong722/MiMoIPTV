; MiMo 网络电视 安装脚本
Name "MiMo 网络电视"
OutFile "MiMoIPTV-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\MiMoIPTV"
InstallDirRegKey HKCU "Software\MiMoIPTV" "InstallDir"
RequestExecutionLevel user
Unicode True
ShowInstDetails show
ShowUnInstDetails show

!define APP_NAME "MiMo 网络电视"
!define APP_EXE "MiMoIPTV.exe"
!define APP_VERSION "1.0.0"

Page directory
Page components
Page instfiles

UninstPage uninstConfirm
UninstPage instfiles

Section "主程序（必装）" SEC_MAIN
  SectionIn RO
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR"
  File /r "dist\MiMoIPTV\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\MiMoIPTV" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV" \
    "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV" \
    "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV" \
    "Publisher" "MiMo Desktop"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV" \
    "UninstallString" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV" \
    "DisplayIcon" "$INSTDIR\${APP_EXE}"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV" \
    "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV" \
    "NoRepair" 1
SectionEnd

Section "桌面快捷方式" SEC_DESKTOP
  CreateShortCut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
SectionEnd

Section "开始菜单快捷方式" SEC_STARTMENU
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
  CreateShortCut "$SMPROGRAMS\${APP_NAME}\卸载.lnk" "$INSTDIR\Uninstall.exe"
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "Software\MiMoIPTV"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MiMoIPTV"
SectionEnd
