; Inno Setup script -- GSH BOOTSTRAPPER installer.
;
; Khac voi installer.iss (bundle full PyInstaller GSH.exe ~500MB), file
; nay bundle CHI source code Python + setup.bat/start.bat. Kich thuoc
; installer ~5-10 MB. Khi user chay:
;
;   1. Wizard extract source vao %LOCALAPPDATA%\GSH (per-user, no UAC).
;   2. Post-install auto chay setup.bat -> setup.bat tu fetch Python 3.13
;      (winget hoac python.org silent), pip install deps, playwright
;      firefox, camoufox binary.
;   3. Sau khi bootstrap done, setup.bat start web UI voi --open-browser
;      -> default browser tu mo tab voi token da gan URL.
;
; Compile:
;   ISCC.exe /DStageDir="C:\path\to\dist\bootstrapper_stage" scripts\installer_bootstrap.iss
;
; Path StageDir tu dong pass tu build_bootstrapper.py.
; Neu run truc tiep ISCC -> se fail vi thieu /DStageDir.

#ifndef StageDir
  #error StageDir chua dinh nghia -- goi qua build_bootstrapper.py hoac pass /DStageDir=<abs>
#endif

#define MyAppName "GSH"
#define MyAppVersion "1.0"
#define MyAppPublisher "GSH"
#define MyAppShortcutTarget "start.bat"
#define MyAppFirstRun "setup.bat"

[Setup]
; AppId khac installer.iss (installer.iss = onefile exe, day = bootstrapper).
; -> user co the cai song song 2 build khac nhau khong xung dot.
AppId={{C7A2D3E4-4B5C-6D7E-8F90-1A2B3C4D0002}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=GSH-Bootstrapper-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableDirPage=auto
; Uninstall icon dung batch shortcut -> khong co .exe icon rieng, dung
; python.exe cua .venv sau khi bootstrap se co, hoac de default.
UninstallDisplayName={#MyAppName} (Bootstrapper)
; Cho phep re-install (upgrade) khong bao ky loi.
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
CloseApplications=force
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create Desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: checkedonce
Name: "runsetup"; Description: "Run first-time setup now (downloads Python + dependencies, ~5-15 min)"; GroupDescription: "Post-install:"; Flags: checkedonce

[Files]
; Recursive copy toan bo stage dir (build_bootstrapper.py da loc secrets +
; runtime data + venv). ExcludeSubdir loc lai defensive lop 2 phong khi
; stage bi contaminate.
Source: "{#StageDir}\*"; DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Excludes: "*.pyc,__pycache__,.venv,runtime,.env,*.db,*.har,*.log"

[Icons]
; Start Menu: shortcut chinh dung start.bat (fast-path).
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppShortcutTarget}"; \
    WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 13; \
    Comment: "Start GSH web UI + open browser"

; Start Menu: shortcut re-run bootstrap (khi upgrade Python 3.13 mac ket).
Name: "{group}\{#MyAppName} (Re-install deps)"; Filename: "{app}\{#MyAppFirstRun}"; \
    WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 21; \
    Comment: "Re-run setup.bat (bootstrap Python + deps)"

Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"

; Desktop: chi shortcut chinh (start.bat).
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppShortcutTarget}"; \
    WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 13; \
    Tasks: desktopicon

[Run]
; Post-install first-time bootstrap: chay setup.bat trong cmd window rieng
; de user thay progress (Python download, pip install ~5-15 min).
;
;   * shellexec + waituntilterminated: cmd.exe mo cua so RIENG chay
;     setup.bat, wizard cho den khi setup xong roi Finish.
;   * skipifsilent: bo qua khi installer chay /SILENT.
;   * Tasks: runsetup: chi chay neu user tick task "Run first-time setup".
;
; setup.bat sau khi cai xong deps se start web UI + tu mo browser
; (--open-browser default). User se thay browser tab GSH web UI sau
; 5-15 phut (lan dau) hoac ~10s (lan sau).
Filename: "{cmd}"; Parameters: "/C ""cd /D ""{app}"" && call setup.bat"""; \
    Description: "Run first-time setup + launch GSH"; \
    Flags: postinstall skipifsilent runascurrentuser; \
    Tasks: runsetup

[UninstallDelete]
; Cleanup runtime data (chi khi user opt-in? -> giu default, xoa het.
; SQLite DB chua credentials -> co the leak neu khong xoa. User quyen luc
; xoa nhanh qua uninstaller.).
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\build"
Type: filesandordirs; Name: "{app}\dist"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: files; Name: "{app}\.env"
Type: dirifempty; Name: "{app}"

[Code]
// Ki\u1ec3m tra internet basic tr\u01b0\u1edbc khi cho user Install. K\u1ebft n\u1ed1i internet
// b\u1eaft bu\u1ed9c v\u00ec setup.bat s\u1ebd t\u1ea3i Python 3.13 + pip deps + Firefox + Camoufox.
// Kh\u00f4ng probe URL c\u1ee5 th\u1ec3 (avoid privacy leak) \u2014 chi5 detect via winsock
// connect: SetupLdr auto-warn n\u1ebfu offline. \u1ede \u0111\u00e2y ch\u1ec9 hi\u1ec7n info banner.

procedure InitializeWizard;
begin
  { Show one-time info before Welcome page. }
  MsgBox(
    'GSH Bootstrapper Installer' + #13#10 + #13#10 +
    'This installer is small (~5-10 MB) but requires INTERNET on first run:' + #13#10 +
    '  * Python 3.13 (~30 MB, winget or python.org silent install)' + #13#10 +
    '  * pip dependencies (~200 MB)' + #13#10 +
    '  * Playwright Firefox driver (~90 MB)' + #13#10 +
    '  * Camoufox stealth browser (~220 MB)' + #13#10 + #13#10 +
    'Total first-run download: ~500 MB. Time: ~5-15 minutes depending on network.' + #13#10 +
    'Subsequent launches use start.bat -> ready in ~2 seconds.',
    mbInformation, MB_OK
  );
end;
