; The Preview uses the pinned x64 Electron payload and the NSIS assisted UI.
; All placement and removal go through the private guard. No stock upgrade,
; process-close, recursive removal, or elevation entry points are included.
Unicode true
RequestExecutionLevel user
Name "K-MAD-Core Preview"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA"
SetCompressor /SOLID lzma
SetCompressorDictSize 32
VIProductVersion "${WINDOWS_VERSION}"
VIAddVersionKey "ProductName" "K-MAD-Core Preview"
VIAddVersionKey "FileDescription" "K-MAD-Core Preview Setup"
VIAddVersionKey "FileVersion" "${PREVIEW_VERSION}"
VIAddVersionKey "LegalCopyright" "K-MAD-Core"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "TextFunc.nsh"
!include "nsDialogs.nsh"

Var Action
Var ResultCode
Var ResultPath
Var Selected
Var Previous
Var DirectoryInput
Var ResultDetail
Var Alternate
Var AlternateButton
!ifdef LICENSE_EN
Var LicenseAccepted
Var LicenseCheckbox
!endif

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!ifdef LICENSE_EN
!define MUI_LICENSEPAGE_CHECKBOX
!define MUI_PAGE_CUSTOMFUNCTION_SHOW ResetLicenseAcceptance
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE RecordLicenseAcceptance
!insertmacro MUI_PAGE_LICENSE "$(PreviewLicenseFile)"
!endif
Page custom DirectoryEnter DirectoryLeave
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TEXT $(FinishedAdvice)
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Japanese"
!ifdef LICENSE_EN
LicenseLangString PreviewLicenseFile ${LANG_ENGLISH} "${LICENSE_EN}"
LicenseLangString PreviewLicenseFile ${LANG_JAPANESE} "${LICENSE_JA}"
LangString LicenseRequired ${LANG_ENGLISH} "Accept the preview terms before installing."
LangString LicenseRequired ${LANG_JAPANESE} "インストールの前にプレビューの利用条件に同意してください。"

Function ResetLicenseAcceptance
  StrCpy $LicenseAccepted 0
  FindWindow $0 "#32770" "" $HWNDPARENT
  ; IDC_LICENSEAGREE in the pinned NSIS license dialog.
  GetDlgItem $LicenseCheckbox $0 1034
  SendMessage $LicenseCheckbox ${BM_SETCHECK} ${BST_UNCHECKED} 0
  GetDlgItem $0 $HWNDPARENT 1
  EnableWindow $0 0
FunctionEnd

Function RecordLicenseAcceptance
  SendMessage $LicenseCheckbox ${BM_GETCHECK} 0 0 $0
  ${If} $0 != ${BST_CHECKED}
    Abort
  ${EndIf}
  StrCpy $LicenseAccepted 1
FunctionEnd
!endif

LangString DirectoryAdvice ${LANG_ENGLISH} "Browse for the exact installation folder or type its path. To create a dedicated subfolder, choose a parent folder. Setup uses the path shown here."
LangString DirectoryAdvice ${LANG_JAPANESE} "［参照…］で導入先そのものを選ぶか、パスを入力してください。専用フォルダを作る場合は、親フォルダを選びます。表示されたパスが導入先です。"
LangString DirectoryTitle ${LANG_ENGLISH} "Installation location"
LangString DirectoryTitle ${LANG_JAPANESE} "導入先の確認"
LangString BrowseLabel ${LANG_ENGLISH} "Browse…"
LangString BrowseLabel ${LANG_JAPANESE} "参照…"
LangString BrowseParent ${LANG_ENGLISH} "Suggest a dedicated subfolder…"
LangString BrowseParent ${LANG_JAPANESE} "親フォルダを選んで専用先を作る…"
LangString DefaultLabel ${LANG_ENGLISH} "Use default"
LangString DefaultLabel ${LANG_JAPANESE} "既定先を使う"
LangString ChooseFolder ${LANG_ENGLISH} "Choose an empty or new folder, suggest a dedicated subfolder, or use the default."
LangString ChooseFolder ${LANG_JAPANESE} "空のフォルダや新しいパスを指定するか、親フォルダから専用先を選ぶか、既定先を使ってください。"
LangString AlternativeLabel ${LANG_ENGLISH} "Use dedicated folder on"
LangString AlternativeLabel ${LANG_JAPANESE} "専用フォルダを選択"
LangString DriveRoot ${LANG_ENGLISH} "A drive itself cannot be the installation folder."
LangString DriveRoot ${LANG_JAPANESE} "ドライブそのものを導入先にはできません。"
LangString NotEmpty ${LANG_ENGLISH} "The exact folder selected contains files or folders. Choose an empty folder or enter a new path."
LangString NotEmpty ${LANG_JAPANESE} "選んだ導入先にはファイルやフォルダがあります。空のフォルダを選ぶか、新しいパスを入力してください。"
LangString ProtectionFailed ${LANG_ENGLISH} "Setup could not verify the required file permissions. See the path below."
LangString ProtectionFailed ${LANG_JAPANESE} "必要なアクセス権を確認できませんでした。対象のパスを確認してください。"
LangString CreateDirectoryDenied ${LANG_ENGLISH} "Windows denied creating a folder at this location."
LangString CreateDirectoryDenied ${LANG_JAPANESE} "Windows がこの場所でのフォルダ作成を拒否しました。"
LangString CreateFileDenied ${LANG_ENGLISH} "Windows denied creating a file at this location."
LangString CreateFileDenied ${LANG_JAPANESE} "Windows がこの場所でのファイル作成を拒否しました。"
LangString RemoveFileDenied ${LANG_ENGLISH} "Windows denied removing or replacing this file."
LangString RemoveFileDenied ${LANG_JAPANESE} "Windows がこのファイルの削除または置換を拒否しました。"
LangString InstallLabel ${LANG_ENGLISH} "Install"
LangString InstallLabel ${LANG_JAPANESE} "インストール"
LangString FinishedAdvice ${LANG_ENGLISH} "Preview is installed. Open K-MAD-Core-Preview from Start to finish first-time setup."
LangString FinishedAdvice ${LANG_JAPANESE} "インストールが完了しました。スタートの K-MAD-Core-Preview から初回設定を始めます。"
LangString UnsafeArgs ${LANG_ENGLISH} "Start this setup normally from Windows Explorer. Setup accepts no command-line options."
LangString UnsafeArgs ${LANG_JAPANESE} "エクスプローラーから通常の手順で起動してください。コマンドラインの指定は使用できません。"
LangString SameOnly ${LANG_ENGLISH} "The previous installation was verified. Setup will use the same folder:"
LangString SameOnly ${LANG_JAPANESE} "前回の設置を確認しました。同じフォルダに再導入します。"
LangString RetainedIdentity ${LANG_ENGLISH} "The app was removed. Setup records and user data were kept. Reinstall at the verified location:"
LangString RetainedIdentity ${LANG_JAPANESE} "アプリを削除しました。設置記録とユーザーデータを保持しています。再導入は確認済みの場所で行ってください。"
LangString RetainedResources ${LANG_ENGLISH} "Contents outside the removal inventory remain in resources. Setup did not delete them."
LangString RetainedResources ${LANG_JAPANESE} "resources に削除対象外の内容が残っています。そのまま保持しました。"
LangString RestoredPermissions ${LANG_ENGLISH} "Setup restored the original permissions on the existing installation folder."
LangString RestoredPermissions ${LANG_JAPANESE} "既存の導入先フォルダのアクセス権を、導入前の状態に戻しました。"
LangString UnconfirmedPermissions ${LANG_ENGLISH} "Setup could not confirm that the original permissions were restored. See the maintenance record for the reason."
LangString UnconfirmedPermissions ${LANG_JAPANESE} "導入前のアクセス権に戻ったことを確認できませんでした。理由は保守記録で確認できます。"
LangString RunningCore ${LANG_ENGLISH} "Save your work and close K-MAD-Core normally, then retry."
LangString RunningCore ${LANG_JAPANESE} "作業を保存してK-MAD-Coreを通常終了し、やり直してください。"
LangString RunningAI ${LANG_ENGLISH} "Save your work and close this AI app normally, then retry:"
LangString RunningAI ${LANG_JAPANESE} "作業を保存し、次のAIアプリを通常終了してからやり直してください。"
LangString RunningUnknown ${LANG_ENGLISH} "Setup cannot identify every running app. Save your work, close K-MAD-Core, then close the AI apps using this connection normally and retry."
LangString RunningUnknown ${LANG_JAPANESE} "稼働中のアプリの起動元をすべて確認できませんでした。作業を保存し、K-MAD-Coreを閉じてから、この接続を使用中のAIアプリを通常終了してやり直してください。"
LangString Failed ${LANG_ENGLISH} "Setup stopped. Check the location and reason below. If Preview or its AI bridge is running, save your work and close it normally. Reconnect the original drive if needed. Retry at the same verified location."
LangString Failed ${LANG_JAPANESE} "処理を中止しました。下の場所と理由を確認してください。Preview や AI 接続が稼働中なら保存して通常終了してください。必要なら元のドライブを接続し、同じ確認済みの場所でやり直してください。"
LangString ProjectFound ${LANG_ENGLISH} "A Project or its adjacent data was found in the installation folder. Check the original and its sidecar before taking any action."
LangString ProjectFound ${LANG_JAPANESE} "導入先に Project または隣接データが見つかりました。別途対応する前に原本と隣接データを確認してください。"

!macro GuardFiles
  InitPluginsDir
  SetOutPath "$PLUGINSDIR\guard"
  File /r "${GUARD}\*"
!macroend

!macro GuardFunctions prefix
  Function ${prefix}RunGuard
    Delete "$PLUGINSDIR\result.txt"
    StrCpy $ResultCode "GUARD_UNAVAILABLE"
    StrCpy $ResultPath "$INSTDIR"
    StrCpy $ResultDetail ""
    StrCpy $Alternate ""
    ClearErrors
    FileOpen $0 "$PLUGINSDIR\selected.txt" w
    IfErrors finish
    FileWriteUTF16LE $0 "$INSTDIR"
    FileClose $0
    IfErrors finish
    nsExec::ExecToStack '"$PLUGINSDIR\guard\python\python.exe" -I -B -m kmad_core.project_preview_maintenance "$PLUGINSDIR\guard" "$PLUGINSDIR\result.txt" "$Action" "$PLUGINSDIR\selected.txt"'
    Pop $2
    Pop $1
    StrCpy $ResultCode "GUARD_UNAVAILABLE"
    StrCpy $ResultPath "$INSTDIR"
    ClearErrors
    FileOpen $0 "$PLUGINSDIR\result.txt" r
    ${IfNot} ${Errors}
      FileReadUTF16LE $0 $ResultCode
      FileReadUTF16LE $0 $ResultPath
      FileReadUTF16LE $0 $ResultDetail
      FileReadUTF16LE $0 $Alternate
      FileClose $0
      ${${prefix}TrimNewLines} $ResultCode $ResultCode
      ${${prefix}TrimNewLines} $ResultPath $ResultPath
      ${${prefix}TrimNewLines} $ResultDetail $ResultDetail
      ${${prefix}TrimNewLines} $Alternate $Alternate
    ${EndIf}
    ${If} $2 != "0"
    ${AndIf} $ResultCode == "OK"
      StrCpy $ResultCode "GUARD_UNAVAILABLE"
    ${EndIf}
    finish:
  FunctionEnd

  Function ${prefix}ReportGuard
    ${Switch} $ResultCode
      ${Case} "RUNNING"
      ${Case} "PROCESS_UNKNOWN"
        ${Switch} $ResultDetail
          ${Case} "CORE"
            StrCpy $0 "$(RunningCore)"
            ${Break}
          ${Case} "BRIDGE_CODEX"
            StrCpy $0 "$(RunningAI) Codex"
            ${Break}
          ${Case} "BRIDGE_CHATGPT"
            StrCpy $0 "$(RunningAI) ChatGPT"
            ${Break}
          ${Default}
            StrCpy $0 "$(RunningUnknown)"
        ${EndSwitch}
        MessageBox MB_ICONSTOP|MB_OK "$0$\r$\n$ResultPath"
        Return
      ${Case} "PROJECT"
        MessageBox MB_ICONSTOP|MB_OK "$(ProjectFound)$\r$\n$ResultPath"
        Return
      ${Case} "SAME_LOCATION_ONLY"
        MessageBox MB_ICONSTOP|MB_OK "$(SameOnly)$\r$\n$ResultPath"
        Return
      ${Case} "DRIVE_ROOT"
        StrCpy $0 "$(DriveRoot)"
        ${Break}
      ${Case} "NOT_EMPTY"
        StrCpy $0 "$(NotEmpty)"
        ${Break}
      ${Case} "PROTECTION_FAILED"
        StrCpy $0 "$(ProtectionFailed)"
        ${Break}
      ${Case} "CANNOT_CREATE_DIRECTORY"
        StrCpy $0 "$(CreateDirectoryDenied)"
        ${Break}
      ${Case} "CANNOT_CREATE_FILE"
        StrCpy $0 "$(CreateFileDenied)"
        ${Break}
      ${Case} "CANNOT_REMOVE_FILE"
        StrCpy $0 "$(RemoveFileDenied)"
        ${Break}
      ${Default}
        StrCpy $0 ""
    ${EndSwitch}
    ${If} $0 != ""
      ${If} $Previous == ""
      ${AndIf} $Action != "uninstall"
        MessageBox MB_ICONSTOP|MB_OK "$0$\r$\n$ResultPath$\r$\n$\r$\n$(ChooseFolder)"
      ${Else}
        MessageBox MB_ICONSTOP|MB_OK "$(Failed)$\r$\n$0$\r$\n$ResultPath"
      ${EndIf}
      Return
    ${EndIf}
    MessageBox MB_ICONSTOP|MB_OK "$(Failed)$\r$\n$ResultCode$\r$\n$ResultPath"
  FunctionEnd
!macroend

!insertmacro GuardFunctions ""
!insertmacro GuardFunctions "un."

Function .onInit
  IfSilent bad
  ; NSIS removes /D from $CMDLINE. Check the original Windows command line.
  System::Call 'kernel32::GetCommandLineW() p .r0'
  System::Call 'shell32::CommandLineToArgvW(p r0, *i .r1) p .r0'
  StrCmp $0 0 bad
  System::Call 'kernel32::LocalFree(p r0) p .r0'
  StrCmp $1 1 0 bad
  !insertmacro MUI_LANGDLL_DISPLAY
  SetShellVarContext current
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\K-MAD-Core-Preview"
  !insertmacro GuardFiles
  StrCpy $Action "inspect"
  Call RunGuard
  ${If} $ResultCode != "OK"
    Call ReportGuard
    Abort
  ${EndIf}
  StrCpy $Previous "$ResultPath"
  ${If} $Previous != ""
    StrCpy $INSTDIR "$Previous"
  ${EndIf}
  StrCpy $Selected "$INSTDIR"
  Return
  bad:
    MessageBox MB_ICONSTOP|MB_OK "$(UnsafeArgs)"
    Abort
FunctionEnd

Function DirectoryEnter
  !insertmacro MUI_HEADER_TEXT "$(DirectoryTitle)" "K-MAD-Core Preview"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Quit
  ${EndIf}
  ${If} $Previous != ""
    ${NSD_CreateLabel} 0 5u 100% 27u "$(SameOnly)"
    Pop $0
    ${NSD_CreateText} 0 35u 100% 13u "$Previous"
    Pop $DirectoryInput
    SendMessage $DirectoryInput ${EM_SETREADONLY} 1 0
  ${Else}
    ${NSD_CreateLabel} 0 5u 100% 27u "$(DirectoryAdvice)"
    Pop $0
    ${NSD_CreateText} 0 35u 77% 13u "$Selected"
    Pop $DirectoryInput
    ${NSD_CreateButton} 80% 34u 20% 15u "$(BrowseLabel)"
    Pop $0
    ${NSD_OnClick} $0 DirectoryBrowse
    ${NSD_CreateButton} 0 54u 34% 15u "$(DefaultLabel)"
    Pop $0
    ${NSD_OnClick} $0 DirectoryDefault
    ${NSD_CreateButton} 36% 54u 64% 15u "$(BrowseParent)"
    Pop $0
    ${NSD_OnClick} $0 DirectoryBrowseParent
    ${NSD_CreateButton} 0 74u 100% 15u ""
    Pop $AlternateButton
    ${NSD_OnClick} $AlternateButton DirectoryAlternative
    ShowWindow $AlternateButton ${SW_HIDE}
  ${EndIf}
  GetDlgItem $0 $HWNDPARENT 1
  ${NSD_SetText} $0 "$(InstallLabel)"
  nsDialogs::Show
FunctionEnd

Function DirectoryBrowse
  Pop $0
  StrCpy $Action "browse"
  Call BrowseFolder
FunctionEnd

Function DirectoryBrowseParent
  Pop $0
  StrCpy $Action "browse-parent"
  Call BrowseFolder
FunctionEnd

Function BrowseFolder
  ${NSD_GetText} $DirectoryInput $0
  nsDialogs::SelectFolderDialog "$(DirectoryTitle)" "$0"
  Pop $0
  ${If} $0 != error
    StrCpy $INSTDIR "$0"
    Call RunGuard
    ${If} $ResultCode == "OK"
      ${NSD_SetText} $DirectoryInput "$ResultPath"
      ShowWindow $AlternateButton ${SW_HIDE}
    ${Else}
      Call UpdateAlternative
      Call ReportGuard
    ${EndIf}
  ${EndIf}
FunctionEnd

Function UpdateAlternative
  ${If} $Alternate != ""
    ${NSD_SetText} $AlternateButton "$(AlternativeLabel) $Alternate"
    ShowWindow $AlternateButton ${SW_SHOW}
  ${Else}
    ShowWindow $AlternateButton ${SW_HIDE}
  ${EndIf}
FunctionEnd

Function DirectoryAlternative
  Pop $0
  ${NSD_SetText} $DirectoryInput "$Alternate"
  ShowWindow $AlternateButton ${SW_HIDE}
FunctionEnd

Function DirectoryDefault
  Pop $0
  ${NSD_SetText} $DirectoryInput "$LOCALAPPDATA\Programs\K-MAD-Core-Preview"
  ShowWindow $AlternateButton ${SW_HIDE}
FunctionEnd

Function DirectoryLeave
  ${NSD_GetText} $DirectoryInput $Selected
  StrCpy $INSTDIR "$Selected"
  StrCpy $Action "select"
  Call RunGuard
  ${If} $ResultCode != "OK"
    ${If} $Previous == ""
      Call UpdateAlternative
    ${EndIf}
    Call ReportGuard
    Abort
  ${EndIf}
FunctionEnd

Section Install
!ifdef LICENSE_EN
  ${If} $LicenseAccepted != 1
    MessageBox MB_ICONSTOP|MB_OK "$(LicenseRequired)"
    Abort
  ${EndIf}
!endif
  SetOutPath "$PLUGINSDIR\guard"
  ClearErrors
  WriteUninstaller "$PLUGINSDIR\guard\Uninstall K-MAD-Core-Preview.exe"
  ${If} ${Errors}
    StrCpy $ResultCode "UNINSTALLER_WRITE_FAILED"
    StrCpy $ResultPath "$INSTDIR"
    Call ReportGuard
    Abort
  ${EndIf}
  SetOutPath "$PLUGINSDIR\guard\payload"
  SetOverwrite on
  File /r "${PAYLOAD}\*"
  StrCpy $Action "install"
  Call RunGuard
  ${If} $ResultCode != "OK"
    Call ReportGuard
    Abort
  ${EndIf}
SectionEnd

Function un.onInit
  IfSilent bad
  ${un.GetParameters} $0
  StrCmp $0 "" 0 bad
  ${un.GetFileName} "$EXEDIR" $0
  StrCmp $0 "~nsu.tmp" normal
  StrCmp $0 "~nsuA.tmp" 0 bad
  normal:
  !insertmacro MUI_LANGDLL_DISPLAY
  SetShellVarContext current
  Return
  bad:
    MessageBox MB_ICONSTOP|MB_OK "$(UnsafeArgs)"
    Abort
FunctionEnd

Section Uninstall
  !insertmacro GuardFiles
  StrCpy $Action "uninstall"
  Call un.RunGuard
  ${If} $ResultCode != "OK"
    Call un.ReportGuard
    Abort
  ${EndIf}
  DetailPrint "$(RetainedIdentity) $ResultPath"
  ${If} $ResultDetail == "RETAINED_RESOURCES"
  ${OrIf} $ResultDetail == "RETAINED_RESOURCES_ACL"
  ${OrIf} $ResultDetail == "RETAINED_RESOURCES_ACL_UNCONFIRMED"
    DetailPrint "$(RetainedResources)"
  ${EndIf}
  ${If} $ResultDetail == "RETAINED_RESOURCES_ACL"
  ${OrIf} $ResultDetail == "RETAINED_IDENTITY_ACL"
    DetailPrint "$(RestoredPermissions)"
  ${EndIf}
  ${If} $ResultDetail == "RETAINED_RESOURCES_ACL_UNCONFIRMED"
  ${OrIf} $ResultDetail == "RETAINED_IDENTITY_ACL_UNCONFIRMED"
    DetailPrint "$(UnconfirmedPermissions)"
  ${EndIf}
SectionEnd
