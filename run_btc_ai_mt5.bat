@echo off
title BOT INSTITUCIONAL BITCOIN AI SCALPER - MT5 [BTCUSD M5]
color 0E
echo ============================================================
echo   🏛️ BOT INSTITUCIONAL BITCOIN AI SCALPER (BTCUSD 5M) - MT5
echo   Ejecucion: MetaTrader 5 Desktop
echo   Modelo: Ensemble LightGBM Sniper (Triple Barrier)
echo   Gestion: TP 1.5x ATR ^| SL 1.0x ATR ^| Time-Stop: 20 velas
echo   Riesgo: 3%% por Trade ^| Notificaciones: Telegram
echo   Auditoria: Dual Logs y CSV estructurado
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
    echo Iniciando BITCOIN AI SCALPER en MetaTrader 5...
    %PY_CMD% .\bot_btc_ai_scalper_mt5.py --symbol BTCUSD --risk 0.03
) else (
    echo Ejecutando con argumentos personalizados: %*
    %PY_CMD% .\bot_btc_ai_scalper_mt5.py %*
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
