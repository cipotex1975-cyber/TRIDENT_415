@echo off
title BOT TRIDENT 415 - MT5 [SWING H4-M15-M5]
color 0E
echo ============================================================
echo         BOT TRIDENT 415 - AUTO-EJECUCION MT5
echo   Estrategia Multi-Temporal: 4H S/R - 15M Wick - 5M Limit
echo   Horarios: Londres (01:00-05:00) y NY (06:30-15:00 GMT-6)
echo   Pares: AUDUSD EURUSD DEU40 GOLD USNDAQ100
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

if "%~1"=="" (
    :: Por defecto intenta cargar la Watchlist Semanal prioritaria (con fallback a lista base)
    %PY_CMD% .\bot_trident_mt5.py --from-watchlist --symbols AUDUSD EURUSD DEU40 GOLD USNDAQ100
) else (
    %PY_CMD% .\bot_trident_mt5.py %*
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
