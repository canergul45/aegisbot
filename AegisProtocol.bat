@echo off
chcp 65001 >nul 2>&1
title ⚡ AEGIS PROTOCOL — Autonomous Video Editor
cd /d "C:\Users\CAN ERGÜL\OneDrive\Masaüstü\AegisProtocol"
call ".venv\Scripts\activate.bat"
python src\core\aegis_launcher.py
pause
