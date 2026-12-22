@echo off
title BOT SCALP-SURFER SMC - MT5 [USNDAQ100 GOLD AUDUSD]
color 0A
echo ============================================================
echo      BOT SCALP-SURFER SMC - RETESTEO POST-CHOCH (M1)
echo   Horario Wall Street: 07:30 AM - 01:30 PM GMT-6 (USNDAQ100)
echo   Horario NY Forex:    06:30 AM - 11:30 AM GMT-6 (AUDUSD)
echo   Activos: USNDAQ100 ^| GOLD ^| AUDUSD (PF 1.27)
echo.
echo   [NOTA]: Para la version optimizada Wyckoff, usa run_vsa_bot.bat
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

%PY_CMD% .\bot_scalp_retest_mt5.py --symbols USNDAQ100 GOLD AUDUSD

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
