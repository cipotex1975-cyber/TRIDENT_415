@echo off
title BOT JUDAS SWING - MT5 [EURUSD AUDUSD USDCAD]
color 0B
echo ============================================================
echo         BOT JUDAS SWING - AUTO-EJECUCION MT5 (M1)
echo   Horario: 01:00 AM - 03:30 AM GMT-6 (Frankfurt / Londres)
echo   Cierre Pre-NY: 06:00 AM GMT-6
echo   Pares: EURUSD (PF 1.54) ^| AUDUSD (PF 1.44) ^| USDCAD (PF 1.40)
echo ============================================================
echo.
cd /d "%~dp0"

:: Verificar que Python este disponible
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

%PY_CMD% .\bot_judas_mt5.py --symbols EURUSD AUDUSD USDCAD GOLD

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
