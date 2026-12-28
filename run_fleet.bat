@echo off
title FLOTA INSTITUCIONAL TRIDENT_415 - LANZADOR MAESTRO
color 0F
echo ============================================================
echo      LANZADOR MAESTRO DE LA FLOTA INSTITUCIONAL MT5
echo ============================================================
echo [1/6] Lanzando BOT JUDAS SWING (EURUSD, AUDUSD, USDCAD)...
start "BOT JUDAS SWING" "%~dp0run_judas.bat"
timeout /t 3 /nobreak >nul

echo [2/6] Lanzando BOT VSA-ABSORPTION 151 (USNDAQ100, GOLD, EURUSD)...
start "BOT VSA-ABSORPTION 151" "%~dp0run_vsa_bot.bat"
timeout /t 3 /nobreak >nul

echo [3/6] Lanzando BOT RANGE-BOX 115 (EURGBP, DEU40, USDCAD, AUDNZD)...
start "BOT RANGE-BOX 115" "%~dp0run_range_box.bat"
timeout /t 3 /nobreak >nul

echo [4/6] Lanzando BOT TRIDENT 415 (Forex & GOLD Swing)...
start "BOT TRIDENT 415" "%~dp0run_trident.bat"
timeout /t 3 /nobreak >nul

echo [5/6] Lanzando BOT GOLD AI SCALPER (XAUUSD M5 - Machine Learning)...
start "BOT GOLD AI SCALPER" "%~dp0run_gold_ai.bat"
timeout /t 3 /nobreak >nul

echo [6/6] Lanzando SCANNER SEMANAL TRIDENT (Daemon en segundo plano)...
start "SCANNER SEMANAL TRIDENT" "%~dp0run_scanner.bat" --daemon

echo.
echo ============================================================
echo  Flota completa + Escaner en ejecucion en ventanas independientes.
echo  Puedes minimizar esta ventana.
echo ============================================================
pause
