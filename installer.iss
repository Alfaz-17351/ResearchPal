; ── ResearchPal Windows installer (Inno Setup 6) ────────────────────────────
; Compile:  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
; Produces: installer_output\ResearchPal_Setup_v1.0.0.exe
; Installs per-user (no admin). Ships the app only — Ollama + models are separate.

#define MyAppName "ResearchPal"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "ResearchPal"
#define MyAppExeName "ResearchPal.exe"

[Setup]
AppId={{B7E9B1C2-9B6E-4E2A-9C3D-RESEARCHPAL01}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\ResearchPal
DefaultGroupName=ResearchPal
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer_output
OutputBaseFilename=ResearchPal_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=
SetupIconFile=
UninstallDisplayName=ResearchPal

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "dist\ResearchPal\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\ResearchPal"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall ResearchPal"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ResearchPal"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch ResearchPal now"; Flags: nowait postinstall skipifsilent

[Messages]
WelcomeLabel2=This will install ResearchPal {#MyAppVersion} on your computer.%n%nNOTE: For offline AI you also need Ollama (https://ollama.ai) and the models llama3.2:3b + nomic-embed-text. See INSTALL.txt. Online use only needs a free API key.
