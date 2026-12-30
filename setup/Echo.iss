; Makes Bookhearth's setup file from the folder that setup\build.py collected.
;   ISCC.exe /DWork=C:\path\to\work setup\Echo.iss
; The work folder also holds Microsoft's MicrosoftEdgeWebview2Setup.exe (https://go.microsoft.com/fwlink/p/?LinkId=2124703).
#ifndef Work
  #error Say where the collected folder is: /DWork=...
#endif
#define Name "Bookhearth"
#define Version "1.0.0"

[Setup]
; Never change AppId: Windows finds the installed app by it, for updates and for removing it.
AppId={{6E1D7B52-0E0B-4F0C-9C53-7B1E5C0A4E21}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=Paraseww
AppPublisherURL=https://github.com/Paraseww/Bookhearth
VersionInfoVersion={#Version}
; For this person only: no administrator password needed.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Bookhearth
DisableDirPage=auto
DisableProgramGroupPage=yes
DefaultGroupName={#Name}
; Windows 11, and Windows 10 in its last version (22H2). 64 bit.
MinVersion=10.0.19045
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile={#Work}\Echo\LICENSE.md
SetupIconFile={#Work}\Echo\backend\bookhearth.ico
UninstallDisplayIcon={app}\backend\bookhearth.ico
UninstallDisplayName={#Name}
WizardStyle=modern
OutputDir={#Work}\..\out
OutputBaseFilename=Bookhearth-Setup-{#Version}
Compression=lzma2/normal
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=8
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Put Bookhearth on the desktop"

[InstallDelete]
; An update starts clean: files of the older version must not stay between the new ones. Books are not kept here.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\frontend"
Type: filesandordirs; Name: "{app}\licences"

[Files]
Source: "{#Work}\Echo\*"; Excludes: "\AppxManifest.xml,\resources.pri,\store"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Work}\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView2

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\backend\desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\backend\bookhearth.ico"; AppUserModelID: "Bookhearth.Desktop"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\backend\desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\backend\bookhearth.ico"; AppUserModelID: "Bookhearth.Desktop"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Getting the part of Windows that shows Bookhearth's screens (needs the internet)..."; Check: NeedsWebView2
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\backend\desktop.py"""; WorkingDir: "{app}"; Description: "Open Bookhearth now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\backend"
Type: dirifempty; Name: "{app}"

[Code]
const
  WebView2 = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  Found: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Found) and (Found <> '') and (Found <> '0.0.0.0');
end;

{ Windows 11 always has it, some computers with Windows 10 do not. }
function NeedsWebView2: Boolean;
begin
  Result := not (HasVersion(HKLM, 'SOFTWARE\WOW6432Node\' + WebView2) or HasVersion(HKLM, 'SOFTWARE\' + WebView2) or
                 HasVersion(HKCU, 'Software\' + WebView2));
end;

{ Removing Bookhearth keeps the books, notes and sign-ins, unless the person says otherwise. A quiet removal always keeps them. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Books, SignIns: String;
begin
  if (CurUninstallStep <> usPostUninstall) or UninstallSilent then
    exit;
  Books := ExpandConstant('{localappdata}\Echo');
  SignIns := GetEnv('USERPROFILE') + '\.echo-audiobook';
  if not DirExists(Books) and not DirExists(SignIns) then
    exit;
  if MsgBox('Do you also want to delete your books, notes and AI sign-ins from Bookhearth?' + #13#10#13#10 +
            'Choose No to keep them. They will be there again if you install Bookhearth later.',
            mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
  begin
    DelTree(Books, True, True, True);
    DelTree(SignIns, True, True, True);
  end;
end;
