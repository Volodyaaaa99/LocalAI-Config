@echo off
chcp 936 >nul
title 资料库模型下载进度
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\AI\Tools\LocalChat\show_progress.ps1"
pause
