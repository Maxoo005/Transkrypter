@echo off
REM Buduje instalator: najpierw aplikacje (dist\Transkrypt), potem dist\installer\Transkrypt-Setup-<wersja>.exe
REM Wymaga Inno Setup 6:  winget install JRSoftware.InnoSetup --scope user
setlocal
call build.bat || exit /b 1
for /f %%v in ('.venv\Scripts\python -c "import tomllib;print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"') do set VER=%%v
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" (
  echo Brak Inno Setup 6. Zainstaluj: winget install JRSoftware.InnoSetup --scope user
  exit /b 1
)
"%ISCC%" /DAppVersion=%VER% installer\transkrypt.iss || exit /b 1
echo.
echo Gotowe: dist\installer\Transkrypt-Setup-%VER%.exe
