@echo off
title AI Racing Coach - SimHub Plugin Installer
echo Starte Installation von SimRacingCoach.SimHubPlugin.dll mit Administrator-Rechten...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0simhub-plugin\build_and_install.ps1\" -Install'"
echo.
echo Fertig! Bitte SimHub jetzt neu starten und unter Settings -^> Plugins "AI Racing Coach Bridge" aktivieren.
pause
