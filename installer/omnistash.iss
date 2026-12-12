; СГЕНЕРИРОВАН tools/build_installer.py - не править вручную.
; Сверка: python tools/build_installer.py --check
; Манифест: PROGRAM_FILES, PROGRAM_DIRS, DOC_FILES, LEGAL_ZIP,
; SHORTCUTS, UNINSTALL_OPTIONS в tools/build_installer.py.

[Setup]
AppId={{6C1B3F5A-9D2E-4E8B-8A47-5F0C2D9E7B13}
AppName=Omnistash
AppVersion=0.1.11
VersionInfoVersion=0.1.11
AppPublisher=Vilminessa
AppPublisherURL=https://github.com/vilminessa/Omnistash
AppSupportURL=https://github.com/vilminessa/Omnistash
DefaultDirName={commonappdata}\Omnistash
DefaultGroupName=Omnistash
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build\package
OutputBaseFilename=Omnistash-Setup
SetupIconFile=..\assets\omnistash.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Omnistash
UninstallDisplayIcon={app}\omnistash_ui.exe

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\Omnistash.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\ui_flutter\build\windows\x64\runner\Release\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\NOTICE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\SOURCE-OFFER.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\release_pack\omnistash-notices.zip"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Omnistash"; Filename: "{app}\Omnistash.exe"; Parameters: "--window"
Name: "{group}\Omnistash: сервер"; Filename: "{app}\Omnistash.exe"
Name: "{group}\Удалить Omnistash"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Omnistash"; Filename: "{app}\Omnistash.exe"; Parameters: "--window"; Tasks: desktopicon

[Run]
Filename: "{app}\Omnistash.exe"; Parameters: "--window"; Description: "{cm:LaunchProgram,Omnistash}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
var
  RemoveProfile: Boolean;
  RemoveCaches: Boolean;

procedure InitializeUninstallProgressForm();
var
  OptionsPage: TNewNotebookPage;
  ConfirmButton: TNewButton;
  TitleText: TNewStaticText;
  ProfileCheck: TNewCheckBox;
  CachesCheck: TNewCheckBox;
  StoragesNote: TNewStaticText;
  ctrl: TWinControl;
  OriginalPageName: string;
  OriginalPageDescription: string;
  OriginalCancelEnabled: Boolean;
  OriginalCancelModalResult: Integer;
begin
  RemoveProfile := False;
  RemoveCaches := False;
  if UninstallSilent then
    exit;

  ctrl := UninstallProgressForm.CancelButton;
  ConfirmButton := TNewButton.Create(UninstallProgressForm);
  ConfirmButton.Parent := UninstallProgressForm;
  ConfirmButton.Left := ctrl.Left - ctrl.Width - ScaleX(10);
  ConfirmButton.Top := ctrl.Top;
  ConfirmButton.Width := ctrl.Width;
  ConfirmButton.Height := ctrl.Height;
  ConfirmButton.TabOrder := ctrl.TabOrder;
  ConfirmButton.Caption := 'Удалить';
  ConfirmButton.ModalResult := mrOK;
  UninstallProgressForm.CancelButton.TabOrder := ConfirmButton.TabOrder + 1;

  OptionsPage := TNewNotebookPage.Create(UninstallProgressForm);
  OptionsPage.Notebook := UninstallProgressForm.InnerNotebook;
  OptionsPage.Parent := UninstallProgressForm.InnerNotebook;
  OptionsPage.Align := alClient;
  UninstallProgressForm.InnerNotebook.ActivePage := OptionsPage;

  TitleText := TNewStaticText.Create(UninstallProgressForm);
  TitleText.Parent := OptionsPage;
  TitleText.Left := ScaleX(10);
  TitleText.Top := ScaleY(10);
  TitleText.Width := ScaleX(360);
  TitleText.AutoSize := False;
  TitleText.Caption := 'Что удалить вместе с программой?';

  ProfileCheck := TNewCheckBox.Create(UninstallProgressForm);
  ProfileCheck.Parent := OptionsPage;
  ProfileCheck.Left := ScaleX(10);
  ProfileCheck.Top := ScaleY(40);
  ProfileCheck.Width := ScaleX(360);
  ProfileCheck.Caption := 'Профиль: %LOCALAPPDATA%\Omnistash (настройки, база, токены)';
  ProfileCheck.Checked := False;

  CachesCheck := TNewCheckBox.Create(UninstallProgressForm);
  CachesCheck.Parent := OptionsPage;
  CachesCheck.Left := ScaleX(10);
  CachesCheck.Top := ScaleY(64);
  CachesCheck.Width := ScaleX(360);
  CachesCheck.Caption := 'Кеши и скачанные инструменты (HLS-кеш, ffmpeg)';
  CachesCheck.Checked := False;

  StoragesNote := TNewStaticText.Create(UninstallProgressForm);
  StoragesNote.Parent := OptionsPage;
  StoragesNote.Left := ScaleX(10);
  StoragesNote.Top := ScaleY(96);
  StoragesNote.Width := ScaleX(360);
  StoragesNote.AutoSize := False;
  StoragesNote.Caption := 'Файлы библиотеки (папки хранилищ) не удаляются никогда.';

  OriginalPageName := UninstallProgressForm.PageNameLabel.Caption;
  OriginalPageDescription := UninstallProgressForm.PageDescriptionLabel.Caption;
  OriginalCancelEnabled := UninstallProgressForm.CancelButton.Enabled;
  OriginalCancelModalResult := UninstallProgressForm.CancelButton.ModalResult;

  UninstallProgressForm.PageNameLabel.Caption := '';
  UninstallProgressForm.PageDescriptionLabel.Caption := '';
  UninstallProgressForm.CancelButton.Enabled := True;
  UninstallProgressForm.CancelButton.ModalResult := mrCancel;

  if UninstallProgressForm.ShowModal = mrCancel then
    Abort;

  ConfirmButton.Visible := False;
  UninstallProgressForm.PageNameLabel.Caption := OriginalPageName;
  UninstallProgressForm.PageDescriptionLabel.Caption := OriginalPageDescription;
  UninstallProgressForm.CancelButton.Enabled := OriginalCancelEnabled;
  UninstallProgressForm.CancelButton.ModalResult := OriginalCancelModalResult;
  UninstallProgressForm.InnerNotebook.ActivePage := UninstallProgressForm.InstallingPage;

  RemoveProfile := ProfileCheck.Checked;
  RemoveCaches := CachesCheck.Checked;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ProfileDir: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    ProfileDir := ExpandConstant('{localappdata}') + '\Omnistash';
    if RemoveProfile then
      DelTree(ProfileDir, True, True, True)
    else if RemoveCaches then
    begin
      DelTree(ProfileDir + '\hls_cache', True, True, True);
      DelTree(ProfileDir + '\bin', True, True, True);
    end;
  end;
end;
