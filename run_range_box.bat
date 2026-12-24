@echo off
chcp 65001 >nul
title BOT INSTITUCIONAL RANGE-BOX 115 - MT5 [EURGBP DEU40 USDCAD AUDNZD]
color 0E
echo ============================================================
echo   🏛️ BOT INSTITUCIONAL RANGE-BOX 115 (1H-15M-5M)
echo   Reversión a la Media en Cajas de Rango (Ciclo 3 Toques)
echo   Horario Activo: Londres (01:00-05:00 AM) ^| NY (06:30 AM-01:30 PM) GMT-6
echo   Activos: EURGBP ^| DEU40 ^| USDCAD ^| AUDNZD
echo   Gestión: TP1 50%% + Break-Even Automático ^| TP2 Extremo Opuesto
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

%PY_CMD% .\bot_range_box_mt5.py --symbols EURGBP,USDCAD

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
