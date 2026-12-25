Unicode true
!include MUI2.nsh
!include nsDialogs.nsh
!include LogicLib.nsh
!include FileFunc.nsh
!define VERSION 2.0.4
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\OptiPC"
Name "OptiPC"
Caption "Installation d'OptiPC"
OutFile "..\OptiPC-Installation.exe"
InstallDir "$LOCALAPPDATA\Programs\OptiPC"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "OptiPC ${VERSION}"
VIProductVersion 2.0.4.0
VIAddVersionKey /LANG=1036 ProductName "OptiPC"
VIAddVersionKey /LANG=1036 FileDescription "Installation d'OptiPC"
VIAddVersionKey /LANG=1036 FileVersion "${VERSION}"
VIAddVersionKey /LANG=1036 ProductVersion "${VERSION}"
VIAddVersionKey /LANG=1036 CompanyName "OptiPC"
VIAddVersionKey /LANG=1036 OriginalFilename "OptiPC-Installation.exe"
VIAddVersionKey /LANG=1036 LegalCopyright "OptiPC"
!define MUI_ICON icon.ico
!define MUI_UNICON icon.ico
Var Portable
Var RadioPortable
Page custom ModePage ModeLeave
!define MUI_PAGE_CUSTOMFUNCTION_PRE DirPre
!define MUI_DIRECTORYPAGE_TEXT_TOP "Choisissez le dossier d'OptiPC, par exemple sur votre clé USB. Rien d'autre ne sera ajouté au PC."
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\OptiPC.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Ouvrir OptiPC"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE French

Function .onInit
  StrCpy $Portable 0
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/PORTABLE" $1
  ${IfNot} ${Errors}
    StrCpy $Portable 1
  ${EndIf}
FunctionEnd

Function ModePage
  !insertmacro MUI_HEADER_TEXT "Comment voulez-vous utiliser OptiPC ?" "Aucun droit administrateur n'est nécessaire à cette étape."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateRadioButton} 0 10u 100% 12u "Installer sur ce PC (conseillé)"
  Pop $1
  ${NSD_CreateLabel} 12u 24u 95% 20u "Ajoute OptiPC au menu Démarrer et au bureau. Se désinstalle depuis les Paramètres de Windows."
  Pop $0
  ${NSD_CreateRadioButton} 0 54u 100% 12u "Version portable, sans installation"
  Pop $RadioPortable
  ${NSD_CreateLabel} 12u 68u 95% 20u "Met OptiPC dans un dossier de votre choix, par exemple sur une clé USB."
  Pop $0
  ${If} $Portable == 1
    ${NSD_Check} $RadioPortable
  ${Else}
    ${NSD_Check} $1
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function ModeLeave
  ${NSD_GetState} $RadioPortable $0
  StrCpy $Portable 0
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\OptiPC"
  ${If} $0 == ${BST_CHECKED}
    StrCpy $Portable 1
    StrCpy $INSTDIR "$EXEDIR\OptiPC"
  ${EndIf}
FunctionEnd

Function DirPre
  ${If} $Portable == 0
    Abort
  ${EndIf}
FunctionEnd

!macro CloseApp
  retry:
  FindWindow $0 "" "OptiPC"
  ${If} $0 <> 0
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "OptiPC est ouvert. Fermez-le, puis cliquez sur Réessayer." /SD IDCANCEL IDRETRY retry
    Abort
  ${EndIf}
!macroend

Section
  !insertmacro CloseApp
  ; Remplace seulement les dossiers de l'appli : les données et le reste sont gardés.
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  SetOutPath "$INSTDIR"
  File ..\stage\OptiPC.exe
  File /r ..\stage\app
  File /r ..\stage\python
  ${If} $Portable == 1
    FileOpen $0 "$INSTDIR\portable.txt" w
    FileWrite $0 "Version portable d'OptiPC."
    FileClose $0
  ${Else}
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\OptiPC.lnk" "$INSTDIR\OptiPC.exe"
    CreateShortcut "$DESKTOP\OptiPC.lnk" "$INSTDIR\OptiPC.exe"
    WriteRegStr HKCU "${UNKEY}" DisplayName "OptiPC"
    WriteRegStr HKCU "${UNKEY}" DisplayVersion "${VERSION}"
    WriteRegStr HKCU "${UNKEY}" DisplayIcon "$INSTDIR\OptiPC.exe"
    WriteRegStr HKCU "${UNKEY}" InstallLocation "$INSTDIR"
    WriteRegStr HKCU "${UNKEY}" UninstallString '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNKEY}" QuietUninstallString '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "${UNKEY}" NoModify 1
    WriteRegDWORD HKCU "${UNKEY}" NoRepair 1
  ${EndIf}
  ReadRegStr $0 HKLM "SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" pv
  ${If} $0 == ""
    ReadRegStr $0 HKCU "Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" pv
  ${EndIf}
  ${If} $0 == ""
    MessageBox MB_OK|MB_ICONINFORMATION "Il manque Microsoft Edge WebView2, nécessaire à OptiPC. Installez-le depuis le site de Microsoft (recherchez « WebView2 Runtime »), puis ouvrez OptiPC." /SD IDOK
  ${EndIf}
SectionEnd

Section Uninstall
  !insertmacro CloseApp
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  Delete "$INSTDIR\OptiPC.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\OptiPC.lnk"
  Delete "$DESKTOP\OptiPC.lnk"
  DeleteRegKey HKCU "${UNKEY}"
  MessageBox MB_YESNO|MB_ICONQUESTION "Supprimer aussi l'historique d'OptiPC ?$\n$\nLes réglages déjà appliqués à Windows restent en place." /SD IDNO IDNO garder
  ; Le fond et les icônes du style XP restent : Windows peut encore les utiliser.
  Delete "$APPDATA\OptiPC\*.*"
  RMDir /r "$APPDATA\OptiPC\webview"
  RMDir /r "$APPDATA\OptiPC\webview2"
  RMDir /r "$APPDATA\OptiPC\runtime"
  RMDir "$APPDATA\OptiPC"
  garder:
SectionEnd
