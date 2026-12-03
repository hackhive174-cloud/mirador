@echo off
REM ============================================
REM   mirador - arranca todo con un solo clic
REM   Dejar este archivo DENTRO de la carpeta mirador
REM ============================================

REM Pararse en la carpeta donde esta este .bat
cd /d "%~dp0"

REM Liberar los puertos por si quedo una instancia vieja colgada (motor 8080,
REM interfaz 8081). Sin esto, la nueva no toma el puerto y seguis viendo la vieja.
echo Liberando los puertos 8080 y 8081 (por si quedo algo de antes)...
powershell -NoProfile -Command "foreach ($p in 8080,8081) { Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue } }"

echo Arrancando el motor (mitmproxy)...
start "mirador-motor" cmd /k ".venv-motor\Scripts\python.exe -m mirador.motor"

echo Arrancando la interfaz (nicegui)...
start "mirador-interfaz" cmd /k ".venv-interfaz\Scripts\python.exe -m mirador.interfaz"

REM Darles unos segundos para que levanten
timeout /t 4 /nobreak >nul

echo Abriendo el panel de mirador en tu navegador normal...
start "" "http://127.0.0.1:8081"

echo Abriendo el Chrome dedicado (con proxy)...
REM Si Chrome esta en otra ruta, cambia la linea de abajo por:
REM   "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
REM --proxy-bypass-list="<-loopback>": que 127.0.0.1 y localhost TAMBIEN pasen por
REM el proxy (Chrome los saltea siempre si no). Hace falta para el servidor objetivo.
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --proxy-server="http://127.0.0.1:8080" --proxy-bypass-list="<-loopback>" --user-data-dir="C:\mirador-chrome"

echo.
echo Listo. Para apagar todo: cerra las dos ventanas negras (Ctrl+C en cada una).
