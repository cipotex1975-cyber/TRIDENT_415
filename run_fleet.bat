@echo off
title FLOTA INSTITUCIONAL TRIDENT_415 - LANZADOR MAESTRO
color 0F
echo ============================================================
echo      LANZADOR MAESTRO DE LA FLOTA INSTITUCIONAL MT5
echo ============================================================
echo [1/3] Lanzando BOT JUDAS SWING (EURUSD, AUDUSD, USDCAD)...
start "BOT JUDAS SWING" "%~dp0run_judas.bat"
timeout /t 3 /nobreak >nul

echo [2/3] Lanzando BOT SCALP-SURFER (USNDAQ100, GOLD, AUDUSD)...
start "BOT SCALP-SURFER" "%~dp0run_scalp.bat"
timeout /t 3 /nobreak >nul

echo [3/3] Lanzando BOT TRIDENT 415 (Forex & GOLD Swing)...
start "BOT TRIDENT 415" "%~dp0run_trident.bat"

echo.
echo ============================================================
echo  Flota completa en ejecucion en ventanas independientes.
echo  Puedes minimizar esta ventana.
echo ============================================================
pause
