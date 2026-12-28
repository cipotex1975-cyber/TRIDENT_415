@echo off
title BOT INSTITUCIONAL GOLD AI SCALPER - MT5 [XAUUSD M5]
color 0E
echo ============================================================
echo   🏛️ BOT INSTITUCIONAL GOLD AI SCALPER (XAUUSD 5M)
echo   Modelo: Ensemble LightGBM (Triple Barrier Method)
echo   Features: 23 Variables Microestructurales + Order Flow
echo   Horario: Londres (01:00-04:30) y Nueva York (06:30-13:00 GMT-6)
echo   Gestion: TP 1.6x ATR ^| SL 1.0x ATR ^| Max Hold: 20 velas
echo   Notificaciones: Telegram ^| Auditoria: Logs y CSV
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
    echo Iniciando GOLD AI SCALPER con configuracion estandar...
    %PY_CMD% .\bot_gold_ai_scalper_mt5.py --symbol GOLD --risk 0.01 --max-spread 35
) else (
    echo Ejecutando con argumentos personalizados: %*
    %PY_CMD% .\bot_gold_ai_scalper_mt5.py %*
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
