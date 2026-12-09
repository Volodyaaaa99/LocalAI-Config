$ErrorActionPreference = "SilentlyContinue"
$size   = 1157671200
$digest = "daec91ffb5dd0c27411bd71f29932917c49cf529a641d0168496c3a501e3062c"
$part   = "C:\AI\Models\blobs\sha256-$digest.downloading"
$dest   = "C:\AI\Models\blobs\sha256-$digest"

Write-Host ""
if (Test-Path $dest) {
  $mb = [math]::Round((Get-Item $dest).Length / 1MB, 1)
  Write-Host "  资料库模型 bge-m3 已经下载完成（$mb MB）" -ForegroundColor Green
  Write-Host "  可以直接用了。想确认的话问一句「资料库好了吗」。"
} elseif (Test-Path $part) {
  $have = (Get-Item $part).Length
  $mb   = [math]::Round($have / 1MB, 1)
  $pct  = [math]::Round($have / $size * 100, 1)
  $rest = [math]::Round(($size - $have) / 1MB, 1)
  $bar  = [string]::new([char]9608, [math]::Max(1, [math]::Floor($pct / 2)))
  Write-Host "  下载进度：$mb MB / 1104 MB   （$pct%）" -ForegroundColor Cyan
  Write-Host "  $bar" -ForegroundColor Cyan
  Write-Host "  还剩约 $rest MB"

  $proc = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like "*dl_bge_chunks*" }
  if ($proc) { Write-Host "  下载程序正在运行（进程 $($proc.ProcessId)），让它继续跑就行。" -ForegroundColor Green }
  else { Write-Host "  下载程序没在跑。双击「继续下载资料库」可以接着下，已下的部分不会丢。" -ForegroundColor Yellow }
} else {
  Write-Host "  还没开始下载。双击「继续下载资料库」即可开始。" -ForegroundColor Yellow
}
Write-Host ""
Write-Host "  提示：电脑进入睡眠会暂停下载，建议这段时间别关机。"
Write-Host ""
Start-Sleep -Seconds 1
