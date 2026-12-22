@echo off
title FLOTA INSTITUCIONAL TRIDENT_415 - LANZADOR MAESTRO
color 0F
echo ============================================================
echo      LANZADOR MAESTRO DE LA FLOTA INSTITUCIONAL MT5
echo ============================================================
echo [1/4] Lanzando BOT JUDAS SWING (EURUSD, AUDUSD, USDCAD)...
start "BOT JUDAS SWING" "%~dp0run_judas.bat"
timeout /t 3 /nobreak >nul

echo [2/4] Lanzando BOT VSA-ABSORPTION 151 (USNDAQ100, GOLD, EURUSD)...
start "BOT VSA-ABSORPTION 151" "%~dp0run_vsa_bot.bat"
timeout /t 3 /nobreak >nul

echo [3/4] Lanzando BOT TRIDENT 415 (Forex & GOLD Swing)...
start "BOT TRIDENT 415" "%~dp0run_trident.bat"
timeout /t 3 /nobreak >nul

echo [4/4] Lanzando SCANNER SEMANAL TRIDENT (Daemon en segundo plano)...
start "SCANNER SEMANAL TRIDENT" "%~dp0run_scanner.bat" --daemon

echo.
echo ============================================================
echo  Flota completa + Escaner en ejecucion en ventanas independientes.
echo  Puedes minimizar esta ventana.
echo ============================================================
pause
