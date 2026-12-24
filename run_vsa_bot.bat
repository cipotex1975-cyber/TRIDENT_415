@echo off
title BOT INSTITUCIONAL VSA-ABSORPTION 151 - MT5 [USNDAQ100 GOLD EURUSD]
color 0B
echo ============================================================
echo   🏛️ BOT INSTITUCIONAL VSA-ABSORPTION 151 (1H-5M-1M)
echo   Multi-Temporal: 1H S/R - 5M Wyckoff VSA - 1M Gatillo Micro-CHoCH
echo   Horario Wall Street: 07:30 AM - 02:30 PM GMT-6 (USNDAQ100)
echo   Horario Metales/NY:  01:00 AM - 05:00 AM / 06:30 AM - 01:30 PM (GOLD)
echo   Activos: USNDAQ100 (Market) ^| GOLD (Limit) ^| EURUSD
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

%PY_CMD% .\bot_vsa_absorption_mt5.py --symbols USNDAQ100,GOLD,EURUSD,GBPUSD,AUDUSD,EURGBP

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
