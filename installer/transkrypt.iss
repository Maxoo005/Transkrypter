; Instalator Transkrypt (Inno Setup 6). Budowanie: build_installer.bat
; albo ręcznie:  ISCC.exe /DAppVersion=1.0.0 installer\transkrypt.iss
; Wejście: dist\Transkrypt\ (PyInstaller). Wyjście: dist\installer\Transkrypt-Setup-<wersja>.exe

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppName "Transkrypt"
#define AppExe "Transkrypt.exe"

[Setup]
; stały identyfikator – dzięki niemu nowa wersja aktualizuje starą zamiast instalować się obok
AppId={{6C1F3B2E-8A4D-4C67-9E2B-5D7A1F0C3B91}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Transkrypt
AppComments=Co zostało powiedziane, zostaje zapisane.
; instalacja dla bieżącego użytkownika – bez uprawnień administratora
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist\installer
OutputBaseFilename=Transkrypt-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
WizardImageFile=wizard.bmp,wizard@2x.bmp
WizardSmallImageFile=wizard-small.bmp,wizard-small@2x.bmp
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
; zamyka działający Transkrypt przy aktualizacji
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "desktopicon"; Description: "Utwórz skrót na pulpicie"; GroupDescription: "Skróty:"

[InstallDelete]
; pliki starej wersji programu (nie dane użytkownika) – żeby po aktualizacji nie zostawały stare biblioteki
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Transkrypt\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Odinstaluj {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Uruchom {#AppName}"; Flags: nowait postinstall skipifsilent

[Messages]
pl.WelcomeLabel2=Ten kreator zainstaluje [name/ver] na tym komputerze.%n%nWszystko działa lokalnie – nagrania nie są nigdzie wysyłane. Przy pierwszej transkrypcji program pobierze model rozpoznawania mowy (ok. 1,6 GB), więc potrzebny będzie wtedy internet.%n%nNotatki AI wymagają darmowego programu Ollama – aplikacja podpowie, jak go dodać.
pl.FinishedLabel=Instalacja [name] zakończona.%n%nTwoja biblioteka nagrań i pobrane modele są w folderze AppData\Local\Transkrypter i zostają także po odinstalowaniu programu.
