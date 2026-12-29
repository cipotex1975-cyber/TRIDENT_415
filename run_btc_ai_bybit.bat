@echo off
title BOT INSTITUCIONAL BITCOIN AI SCALPER - BYBIT V5 [BTCUSDT M5]
color 0B
echo ============================================================
echo   🏛️ BOT INSTITUCIONAL BITCOIN AI SCALPER (BTCUSDT 5M)
echo   Exchange: Bybit v5 API (Futuros Perpetuos USDT)
echo   Modelo: Ensemble LightGBM Sniper (Triple Barrier)
echo   Gestion: TP 1.5x ATR ^| SL 1.0x ATR ^| Time-Stop: 20 velas
echo   Margen: Isolated Margin ^| Apalancamiento: 10x ^| Riesgo: 3%%
echo   Notificaciones: Telegram ^| Auditoria: Dual Logs y CSV
echo ============================================================
echo.
cd /d "%~dp0"

:: Detectar ejecutable de Python disponible
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    set PY_CMD=py
) else (
    set PY_CMD=python
)

if "%~1"=="" (
    echo Iniciando BITCOIN AI SCALPER en Bybit - Modo Testnet / Demo por defecto...
    %PY_CMD% .\bot_btc_ai_scalper_bybit.py --config config_btc_ai_scalper.json
) else (
    echo Ejecutando con argumentos personalizados: %*
    %PY_CMD% .\bot_btc_ai_scalper_bybit.py %*
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] El bot finalizo con errores.
    pause
)
