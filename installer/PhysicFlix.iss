; Instalador do PhysicFlix (Inno Setup 6). Compile com o build.bat,
; ou à mão:  ISCC.exe /DAppVersion=2.2.0 installer\PhysicFlix.iss
#ifndef AppVersion
  #define AppVersion "2.2.0"
#endif
#define AppName "PhysicFlix"
#define AppExe  "PhysicFlix.exe"

[Setup]
AppId={{9C4E2B71-5A3D-4F60-8E1B-7D2C6A0F3B95}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=PhysicFlix
DefaultDirName={autopf}\PhysicFlix
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; instala só para o usuário atual (sem administrador); a tela deixa escolher "todos os usuários"
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=PhysicFlix-Setup-{#AppVersion}
SetupIconFile=..\assets\physicflix.ico
UninstallDisplayIcon={app}\{#AppExe}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"
Name: "bigpicture"; Description: "Criar atalho ""PhysicFlix (Big Picture)"" para usar com controle"; GroupDescription: "Atalhos:"; Flags: unchecked
Name: "ferramentas"; Description: "Baixar o VLC e as ferramentas de disco ao abrir (VLC, ffmpeg, dvdauthor, spumux, mkisofs, tsMuxeR; fontes oficiais, conferidas por SHA-256)"; GroupDescription: "Programas:"

[Files]
Source: "..\dist\PhysicFlix\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
; pedido para o PhysicFlix baixar as ferramentas na primeira abertura (ele apaga o valor depois de ler)
Root: HKCU; Subkey: "Software\PhysicFlix"; ValueType: dword; ValueName: "InstallTools"; ValueData: 1; Tasks: ferramentas; Flags: uninsdeletekey; Check: not IsUpdate

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autoprograms}\{#AppName} (Big Picture)"; Filename: "{app}\{#AppExe}"; Parameters: "--bigpicture"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{autodesktop}\{#AppName} (Big Picture)"; Filename: "{app}\{#AppExe}"; Parameters: "--bigpicture"; Tasks: bigpicture

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Instalando o Microsoft Edge WebView2..."; Check: NeedsWebView2; Flags: waituntilterminated skipifdoesntexist
Filename: "{app}\{#AppExe}"; Description: "Abrir o {#AppName} agora"; Flags: nowait postinstall skipifsilent
; atualização automática (o PhysicFlix roda este instalador com /VERYSILENT /update=1): reabre o app no fim
Filename: "{app}\{#AppExe}"; Parameters: "{param:relaunch|}"; Flags: nowait; Check: IsUpdate

[Code]
var
  DownloadPage: TDownloadWizardPage;

{ WebView2 é o "motor" que desenha a interface. O Windows 11 já traz; alguns Windows 10 não. }
function NeedsWebView2: Boolean;
var
  V: String;
begin
  Result := not (
    RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V) or
    RegQueryStringValue(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V) or
    RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V));
  if not Result then
    Result := (V = '') or (V = '0.0.0.0');
end;

{ Atualização feita pelo próprio PhysicFlix (parâmetro /update=1): não repete pedidos da primeira instalação. }
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), 'Baixando o Microsoft Edge WebView2...', nil);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpReady) and NeedsWebView2 then begin
    DownloadPage.Clear;
    DownloadPage.Add('https://go.microsoft.com/fwlink/p/?LinkId=2124703', 'MicrosoftEdgeWebview2Setup.exe', '');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
      except
        MsgBox('Não consegui baixar o WebView2 (sem internet?). O PhysicFlix será instalado mesmo assim; ' +
               'se ele não abrir, instale o "Microsoft Edge WebView2 Runtime" pelo site da Microsoft.', mbInformation, MB_OK);
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if CurUninstallStep = usPostUninstall then begin
    Data := ExpandConstant('{localappdata}\PhysicFlix');
    if DirExists(Data) and (MsgBox('Apagar também seu acervo (catálogo, perfis, configurações e ferramentas baixadas) em ' + Data + '?' + #13#10#13#10 +
        'Escolha "Não" para manter tudo caso instale de novo.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
      DelTree(Data, True, True, True);
  end;
end;
