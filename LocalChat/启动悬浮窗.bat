@echo off
chcp 936 >nul
set "HERE=%~dp0"
if not exist "%HERE%widget.py" goto NOWIDGET
where pythonw >nul 2>nul
if %errorlevel%==0 goto RUNPW
where python >nul 2>nul
if %errorlevel%==0 goto RUNP
goto NOPY
:RUNPW
start "" pythonw "%HERE%widget.py"
goto END
:RUNP
start "" python "%HERE%widget.py"
goto END
:NOWIDGET
echo 找不到 widget.py，请确认文件是否完整。
pause
goto END
:NOPY
echo 没找到 Python。请在 PowerShell 里手动执行：
echo   cd "C:\AI\Tools\LocalChat"
echo   python widget.py
pause
:END