@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo [1/5] Verification de Python 64 bits...
py -3.12 -c "import struct,sys; assert struct.calcsize('P')*8==64, 'Python doit etre 64 bits'; print(sys.version)"
if errorlevel 1 goto :error

echo [2/5] Creation de l'environnement de build...
if not exist .venv py -3.12 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip wheel
python -m pip install -r requirements-dev.txt
if errorlevel 1 goto :error

echo [3/5] Tests...
python -m pytest tests -q
if errorlevel 1 goto :error

echo [4/5] Compilation PyInstaller...
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
pyinstaller --noconfirm --clean ForexSignalIntelligence.spec
if errorlevel 1 goto :error

echo [5/5] Test de lancement diagnostic de l'executable...
start /wait "" "dist\ForexSignalIntelligence\ForexSignalIntelligence.exe" --diagnostic --no-dialog
rem Code 2 est attendu sur un PC de build sans terminal MT5 ; tout code superieur est une erreur.
if errorlevel 3 goto :error
if not exist "%USERPROFILE%\Documents\ForexSignalIntelligence\Logs\diagnostic.txt" goto :error

where ISCC.exe >nul 2>nul
if not errorlevel 1 (
  echo Creation de l'installateur Inno Setup...
  ISCC.exe installer.iss
) else (
  echo Inno Setup absent : dossier portable disponible dans dist\ForexSignalIntelligence
)
echo.
echo BUILD TERMINE.
echo Dossier portable : %CD%\dist\ForexSignalIntelligence
echo Installateur      : %CD%\dist\installer\ForexSignalIntelligence-Setup.exe
exit /b 0

:error
echo.
echo ECHEC DU BUILD. Consultez les lignes ci-dessus.
exit /b 1
