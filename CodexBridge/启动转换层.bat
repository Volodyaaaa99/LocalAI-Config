@echo off
chcp 936 >nul
set LITELLM_LOCAL_MODEL_COST_MAP=True
set LITELLM_DONT_SHOW_FEEDBACK_BOX=True
cd /d "C:\AI\Tools\CodexBridge"
if exist "C:\AI\Tools\CodexBridge\venv\Scripts\litellm.exe" (
  start "" /min "C:\AI\Tools\CodexBridge\venv\Scripts\litellm.exe" --config "C:\AI\Tools\CodexBridge\config.yaml" --port 8899 --host 127.0.0.1
) else (
  echo 没找到转换层，请确认 C:\AI\Tools\CodexBridge\venv 存在。
  pause
)
