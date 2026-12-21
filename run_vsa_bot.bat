@echo off
title BOT INSTITUCIONAL VSA-ABSORPTION 151 (1H-5M-1M) - MT5 AUTO-TRADING
color 0B

echo ===============================================================================
echo   🏛️ INICIANDO BOT MT5: ESTRATEGIA INSTITUCIONAL VSA-ABSORPTION 151
echo   Multi-Temporal (1H S/R - 5M Wyckoff - 1M Gatillo Micro-CHoCH)
echo ===============================================================================
echo.

:: Configuración de Símbolos y Parámetros
set SYMBOLS=USNDAQ100,GOLD,EURUSD
set RISK=0.01

echo [INFO] Activos seleccionados : %SYMBOLS%
echo [INFO] Riesgo por trade     : 1.0%%
echo.
echo Presione CTRL+C en cualquier momento para detener el bot con seguridad.
echo ===============================================================================
echo.

python bot_vsa_absorption_mt5.py --symbols %SYMBOLS% --risk %RISK%

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot se ha detenido con codigo de error %ERRORLEVEL%.
    pause
)
