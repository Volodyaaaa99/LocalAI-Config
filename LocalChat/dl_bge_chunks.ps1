# bge-m3 分块下载：每块 8MB 独立连接，断点续传，慢也不怕
# 只写 C:\AI\Models\blobs
$proxy    = "http://127.0.0.1:12450"
$blobsDir = "C:\AI\Models\blobs"
$log      = "C:\AI\Tools\LocalChat\dl_bge.log"
$size     = 1157671200
$digest   = "daec91ffb5dd0c27411bd71f29932917c49cf529a641d0168496c3a501e3062c"
$url      = "https://registry.ollama.ai/v2/library/bge-m3/blobs/sha256:" + $digest

function Log($m) {
  Add-Content -Path $log -Value ((Get-Date -Format "HH:mm:ss") + "  " + $m) -Encoding UTF8
}

# 清理旧的不完整文件
# 保留已有进度，实现断点续传

$dest = Join-Path $blobsDir ("sha256-" + $digest)
$part = $dest + ".downloading"
$chunk = 8MB
$tmp  = Join-Path $blobsDir "_chunk.tmp"

Log "===== 分块下载开始（每块 8MB）====="
if (-not (Test-Path $part)) {
  $fs = [System.IO.File]::Open($part, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write)
  $fs.Close()
}
$have = (Get-Item $part).Length
Log ("从 " + ("{0:N1}" -f ($have/1MB)) + " MB 处继续")
$round = 0
$lastLog = -1

while ($have -lt $size) {
  $round++
  $end = [Math]::Min($have + $chunk - 1, $size - 1)
  $want = $end - $have + 1
  $ok = $false
  for ($try = 1; $try -le 5; $try++) {
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
    & curl.exe -sS -L --proxy $proxy -r "$have-$end" -o $tmp --max-time 300 --connect-timeout 20 $url 2>$null | Out-Null
    if ((Test-Path $tmp) -and ((Get-Item $tmp).Length -eq $want)) { $ok = $true; break }
    Start-Sleep -Seconds 3
  }
  if (-not $ok) {
    Log ("第 " + $round + " 块失败，30 秒后重试整块")
    Start-Sleep -Seconds 30
    continue
  }
  $fs = [System.IO.File]::Open($part, [System.IO.FileMode]::Append, [System.IO.FileAccess]::Write)
  $in = [System.IO.File]::OpenRead($tmp)
  $in.CopyTo($fs)
  $in.Close(); $fs.Close()
  Remove-Item $tmp -Force -ErrorAction SilentlyContinue
  $have = (Get-Item $part).Length

  $pct = [math]::Round($have / $size * 100, 1)
  if ($pct -ge $lastLog + 5) {
    $lastLog = [math]::Floor($pct)
    Log ("进度 " + $pct + "%  " + ("{0:N1}" -f ($have/1MB)) + " / " + ("{0:N1}" -f ($size/1MB)) + " MB")
  }
}

Log "下载完成，开始校验"
$h = (Get-FileHash $part -Algorithm SHA256).Hash.ToLower()
if ($h -eq $digest) {
  Move-Item $part $dest -Force
  Log "SHA256 校验通过"

  $mfTxt = [System.IO.File]::ReadAllText("C:\AI\Tools\LocalChat\bge-m3-manifest.json", [System.Text.Encoding]::UTF8)
  foreach ($d in @("C:\AI\Models\manifests\registry.ollama.ai\library\bge-m3", "C:\AI\Models\manifests-v2\ollama.com\library\bge-m3")) {
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
    [System.IO.File]::WriteAllText((Join-Path $d "latest"), $mfTxt, (New-Object System.Text.UTF8Encoding($false)))
    Log ("manifest 已写入 " + $d)
  }
  Log "===== 全部完成 ====="
} else {
  Log ("SHA256 不符，实际 " + $h)
}
