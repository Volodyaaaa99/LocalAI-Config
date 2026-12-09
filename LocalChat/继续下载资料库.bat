@echo off
chcp 936 >nul
title 继续下载资料库模型
echo 正在后台继续下载 bge-m3（断点续传，已下的部分不会重下）……
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -File "C:\AI\Tools\LocalChat\dl_bge_chunks.ps1"
ping -n 3 127.0.0.1 >nul
echo 已在后台启动。可以关掉这个窗口，下载会继续。
ping -n 4 127.0.0.1 >nul
