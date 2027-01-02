@echo off
title AI Racing Coach - Windows Installer
echo Starte gefuehrte Windows-Installationsroutine mit Administrator-Rechten...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -NoExit -File \"%~dp0simhub-plugin\install_wizard.ps1\"'"
