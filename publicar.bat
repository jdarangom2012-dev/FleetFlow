@echo off
rem ==========================================================================
rem  FleetFlow AI - Publicar cambios en Contabo (fleetflow.nautilustech.app)
rem  Uso: doble clic, o en CMD desde D:\Obras\FleetFlow:  publicar.bat
rem  Hace: sube el codigo a GitHub, arma la imagen, la envia al servidor,
rem        cambia FF_VERSION (con copia de .env.prod) y reinicia FleetFlow.
rem  No toca la base de datos ni las otras apps del servidor.
rem ==========================================================================
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "SERVIDOR=nautilus@45.66.138.183"
set "LLAVE=%USERPROFILE%\.ssh\oracle_nautilus"
set "CARPETA=/opt/fleetflow"
set "COMPOSE=docker compose -p fleetflow-prod -f compose.prod.yml -f compose.vm-azure.yml --env-file .env.prod"
set "SITIO=https://fleetflow.nautilustech.app/privacidad/"

for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmm"') do set "TAG=%%i"
set "TAR=%TEMP%\fleetflow-%TAG%.tar"

echo.
echo === FleetFlow: publicar version %TAG% ===
echo.

rem --- 0. Revisiones previas ------------------------------------------------
docker info >nul 2>&1
if errorlevel 1 (
  echo [X] Docker Desktop no esta abierto. Abrelo, espera "Engine running" y vuelve a ejecutar.
  goto :fallo
)
if not exist "%LLAVE%" (
  echo [X] No encuentro la llave SSH en %LLAVE%
  goto :fallo
)
git status --porcelain | findstr /r /v "^??" >nul
if not errorlevel 1 (
  echo [!] Hay cambios sin commit. Se publicara lo que esta en la carpeta, pero no quedara en GitHub.
  choice /m "Continuar de todos modos"
  if errorlevel 2 goto :fallo
)

rem --- 1. GitHub -------------------------------------------------------------
echo.
echo [1/6] Subiendo el codigo a GitHub...
git push origin main
if errorlevel 1 echo [!] No se pudo subir a GitHub. Sigo con la publicacion; revisa el push despues.

rem --- 2. Estilos del panel --------------------------------------------------
echo.
echo [2/6] Compilando los estilos del panel (Tailwind)...
if exist "backend\.venv\Scripts\python.exe" (
  pushd backend
  set "DJANGO_SETTINGS_MODULE=config.settings.development"
  .venv\Scripts\python.exe manage.py tailwind build
  if errorlevel 1 echo [!] No se pudieron compilar los estilos; se usan los que ya estaban.
  popd
) else (
  echo [!] No encuentro backend\.venv; se usan los estilos que ya estaban.
)

rem --- 3. Imagen -------------------------------------------------------------
echo.
echo [3/6] Armando la imagen fleetflow:%TAG% ...
docker build -f deploy/Dockerfile -t fleetflow:%TAG% .
if errorlevel 1 goto :fallo
docker save -o "%TAR%" fleetflow:%TAG%
if errorlevel 1 goto :fallo

rem --- 4. Envio al servidor --------------------------------------------------
echo.
echo [4/6] Enviando la imagen al servidor (puede tardar unos minutos)...
scp -i "%LLAVE%" "%TAR%" %SERVIDOR%:/tmp/
if errorlevel 1 goto :fallo
ssh -i "%LLAVE%" %SERVIDOR% "docker load -i /tmp/fleetflow-%TAG%.tar && rm -f /tmp/fleetflow-%TAG%.tar"
if errorlevel 1 goto :fallo
del "%TAR%" >nul 2>&1

rem --- 5. Cambio de version y reinicio ---------------------------------------
echo.
echo [5/6] Cambiando a la version %TAG% y reiniciando FleetFlow...
ssh -i "%LLAVE%" %SERVIDOR% "cd %CARPETA% && cp .env.prod .env.prod.antes-%TAG% && sed -i 's/^FF_VERSION=.*/FF_VERSION=%TAG%/' .env.prod && %COMPOSE% up -d && docker ps --format '{{.Names}} {{.Image}} {{.Status}}' | grep fleetflow-prod"
if errorlevel 1 (
  echo [X] Fallo el reinicio. Para volver a la version anterior ejecuta:
  echo     ssh -i "%LLAVE%" %SERVIDOR% "cd %CARPETA% && cp .env.prod.antes-%TAG% .env.prod && %COMPOSE% up -d"
  goto :fallo
)

rem --- 6. Verificacion -------------------------------------------------------
echo.
echo [6/6] Verificando el sitio...
timeout /t 15 /nobreak >nul
for /f %%c in ('curl -s -o NUL -w "%%{http_code}" %SITIO%') do set "CODIGO=%%c"
if "%CODIGO%"=="200" (
  echo [OK] FleetFlow responde 200. Version publicada: %TAG%
) else (
  echo [!] El sitio respondio "%CODIGO%". Espera un minuto y abre %SITIO%
  echo     Para volver a la version anterior:
  echo     ssh -i "%LLAVE%" %SERVIDOR% "cd %CARPETA% && cp .env.prod.antes-%TAG% .env.prod && %COMPOSE% up -d"
)
echo.
pause
exit /b 0

:fallo
if exist "%TAR%" del "%TAR%" >nul 2>&1
echo.
echo [X] La publicacion se detuvo. Nada mas cambio en el servidor despues del ultimo paso exitoso.
pause
exit /b 1
