@echo off
chcp 936 >nul
title 本地 AI 助手
cd /d "%~dp0"

powershell -NoProfile -Command "try{[void](New-Object Net.Sockets.TcpClient('127.0.0.1',7860))}catch{exit 1}" >nul 2>nul
if errorlevel 1 goto fresh
echo 服务已经在运行，直接打开页面……
start "" http://127.0.0.1:7860
ping -n 3 127.0.0.1 >nul
exit /b 0

:fresh
echo ============================================================
echo   正在启动本地 AI 助手
echo   浏览器会自动打开 http://127.0.0.1:7860
echo   关掉这个黑窗口就等于停止服务
echo ============================================================
echo.
where python >nul 2>nul
if errorlevel 1 goto trypy
python server.py
goto done

:trypy
where py >nul 2>nul
if errorlevel 1 goto nopython
py server.py
goto done

:nopython
echo 没有找到 Python。
echo 请在 PowerShell 里手动执行：
echo   cd "C:\AI\Tools\LocalChat"
echo   python server.py
pause
exit /b 1

:done
if errorlevel 1 echo.
if errorlevel 1 echo 服务异常退出，请把上面的错误信息截图发给我。
if errorlevel 1 pause
exit /b 0
