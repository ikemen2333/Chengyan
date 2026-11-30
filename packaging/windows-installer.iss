; Values marked @@...@@ are filled by scripts/build_installer.py.
[Setup]
AppId={{7495DC4D-1854-4F7F-A1D9-21D966A6F50C}
AppName=澄言
AppVersion=@@VERSION@@
AppPublisher=Chengyan contributors
UninstallDisplayName=澄言
DefaultDirName={localappdata}\Programs\Chengyan
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
WizardStyle=modern
SetupIconFile=@@ICON@@
UninstallDisplayIcon={app}\Chengyan.exe
OutputDir=@@OUTPUT@@
OutputBaseFilename=Chengyan-v@@VERSION@@-setup-x64
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
LicenseFile=@@LICENSE@@
AppCopyright=AGPL-3.0-or-later
VersionInfoDescription=澄言安装程序
VersionInfoProductName=澄言
VersionInfoVersion=@@VERSION@@

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式"

[Files]
Source: "@@PAYLOAD@@\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\澄言"; Filename: "{app}\Chengyan.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Chengyan.exe"; AppUserModelID: "Chengyan.Desktop"
Name: "{userdesktop}\澄言"; Filename: "{app}\Chengyan.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Chengyan.exe"; AppUserModelID: "Chengyan.Desktop"; Tasks: desktopicon

[Run]
Filename: "{app}\Chengyan.exe"; Description: "打开澄言"; Flags: nowait postinstall skipifsilent
