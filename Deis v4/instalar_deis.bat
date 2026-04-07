@echo off
title DEIS Instalador

echo.
echo ============================================
echo   D.E.I.S - Instalador de dependencias
echo ============================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python no encontrado. Instala Python 3.9+ desde python.org
    pause
    exit /b 1
)
echo [OK] Python detectado

echo.
echo Instalando dependencias...
echo.

pip install groq pillow pyautogui flask flask-cors psutil edge-tts speechrecognition pygetwindow pyperclip cryptography

echo.
echo [OK] Dependencias instaladas

where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo [INFO] ffmpeg no encontrado - STT funcionara igual
) else (
    echo [OK] ffmpeg detectado
)

echo.
echo Creando deis_start.vbs...

set "DIR=%~dp0"
if "%DIR:~-1%"=="\" set "DIR=%DIR:~0,-1%"

(
echo Set oShell = CreateObject("WScript.Shell"^)
echo oShell.Run "cmd /c python """ ^& "%DIR%" ^& "\deis_agent.py""", 0, False
) > "%DIR%\deis_start.vbs"

echo [OK] deis_start.vbs creado

echo.
echo Creando acceso directo de inicio automatico...

set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"

powershell -Command "$ws=New-Object -ComObject WScript.Shell; $s=$ws.CreateShortcut('%STARTUP%\DEIS.lnk'); $s.TargetPath='%DIR%\deis_start.vbs'; $s.WorkingDirectory='%DIR%'; $s.Description='DEIS Asistente Virtual'; $s.Save()"

if exist "%STARTUP%\DEIS.lnk" (
    echo [OK] DEIS arrancara solo al encender la PC
) else (
    echo [AVISO] Copia deis_start.vbs manualmente a: Win+R -> shell:startup
)

echo.
echo ============================================
echo   INSTALACION COMPLETA
echo ============================================
echo.
echo Pasos:
echo   1. Doble clic en deis_start.vbs para iniciar
echo   2. Abre deis_ui.html en tu navegador
echo   3. Presiona F9 para hablar con Deis
echo.
pause
