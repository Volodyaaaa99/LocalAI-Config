# 本地 AI 配置备份仓库

这台电脑上本地 AI 环境的**配置、代码、记忆、文档**。不含模型文件，不含 API Key。

## 目录说明

| 目录 | 内容 |
|---|---|
| `LocalChat/` | 本地对话系统：7860 服务（`server.py`）、悬浮窗（`widget.py`）、记忆模块（`memory.py`）、前端（`index.html`）、人设（`persona.md`） |
| `CodexBridge/` | Codex ↔ DeepSeek 转换层配置（`config.yaml.example` 是脱敏模板，真实 key 不在这里） |
| `codex/` | Codex 客户端配置 `config.toml`（已指向本地转换层，不含真实 key） |
| `Documentation/` | 项目总结、使用说明等文档 |

## 恢复步骤（换电脑 / 重装后）

1. 装 Python 3.12 与 Ollama，设置 `OLLAMA_MODELS=C:\AI\Models`
2. 拉模型：
   ```
   ollama pull qwen3:4b-instruct-2507-q4_K_M
   ollama pull bge-m3
   ```
3. 把 `LocalChat/` 拷到 `C:\AI\Tools\LocalChat`
4. 双击 `启动本地AI.bat`，浏览器打开 <http://127.0.0.1:7860>
5. 想恢复 Codex：把 `CodexBridge/config.yaml.example` 复制成 `config.yaml`，把里面 `YOUR_DEEPSEEK_KEY_HERE` 换成你自己的 key；再装 litellm：
   ```
   cd C:\AI\Tools\CodexBridge
   python -m venv venv
   venv\Scripts\pip install litellm
   ```
6. 把 `codex/config.toml` 拷回 `C:\Users\<用户名>\.codex\`

## 重要提醒

- **不要往这个仓库里放 `config.yaml`（含真实 key）、`opencode.db`、模型文件**。`.gitignore` 已经拦住了，但别手动加。
- 记忆文件（`LocalChat/memory/`）里可能有你的个人偏好，**仓库必须设为 Private**。
