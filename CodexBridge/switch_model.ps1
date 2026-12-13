# 切换 Codex 使用的模型，并重启 Codex 让设置生效。
# 用法：powershell -ExecutionPolicy Bypass -File switch_model.ps1 -Model deepseek-v4-pro
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("deepseek-flash", "deepseek-v4-pro", "qwen-local")]
    [string]$Model
)

$ErrorActionPreference = "Stop"
$cfg = Join-Path $env:USERPROFILE ".codex\config.toml"
if (-not (Test-Path $cfg)) { throw "找不到 $cfg" }

# 备份一次（只留最近一份，避免堆垃圾）
Copy-Item $cfg "$cfg.bak" -Force

$lines = [System.IO.File]::ReadAllLines($cfg, [System.Text.Encoding]::UTF8)
$hit = $false
for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match '^\s*model\s*=\s*"') {
        $lines[$i] = 'model = "' + $Model + '"'
        $hit = $true
        break
    }
}
if (-not $hit) { throw "config.toml 里没有找到 model = 这一行" }

[System.IO.File]::WriteAllText($cfg, ($lines -join "`r`n") + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Codex 模型已切换为：$Model"

# 检查桥是否在跑（不在就等看门狗，最多 90 秒）
$deadline = (Get-Date).AddSeconds(90)
while (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 8899 -InformationLevel Quiet)) {
    if ((Get-Date) -gt $deadline) { Write-Host "警告：转换层没起来，请查看 watchdog.log" ; break }
    Start-Sleep -Seconds 3
}

# 重启 Codex 应用
Get-Process ChatGPT -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 3
Start-Process "shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App"
Write-Host "Codex 已重启。"
