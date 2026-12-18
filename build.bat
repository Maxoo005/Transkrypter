@echo off
REM Buduje aplikacje do folderu dist\Transkrypt
if not exist .venv (
  py -3.12 -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\pyinstaller transkrypter.spec --noconfirm
echo.
echo Gotowe: dist\Transkrypt\Transkrypt.exe
