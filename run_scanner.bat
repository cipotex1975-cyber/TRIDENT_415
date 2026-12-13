@echo off
title SCANNER SEMANAL TRIDENT 415 - MT5 [MULTI-ACTIVO H4]
color 0B
echo ============================================================
echo       ESCANER SEMANAL MULTI-ACTIVO TRIDENT 415
echo   Universo: Forex Majors, Metales, Indices y Acciones
echo   Deteccion de Zonas 4H, EMA50 y Opportunity Score
echo ============================================================
echo.
cd /d "%~dp0"

:: Intentar forzar Python 3.12 (compatible con MetaTrader5)
py -3.12 --version >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    set PY_CMD=py -3.12
) else (
    where py >nul 2>nul
    if %ERRORLEVEL% EQU 0 (
        set PY_CMD=py
    ) else (
        set PY_CMD=python
    )
)

:: Si se pasaron argumentos por linea de comando (ej: --now, --daemon), usarlos
:: Si no se pasaron argumentos, ejecutar en modo --daemon para persistencia en VPS
if "%~1"=="" (
    echo Iniciando en modo DAEMON para VPS (chequeo dominical automatico)...
    %PY_CMD% .\scan_trident_weekly.py --daemon
) else (
    echo Ejecutando con argumentos: %*
    %PY_CMD% .\scan_trident_weekly.py %*
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El escaner finalizo con errores.
    pause
)
