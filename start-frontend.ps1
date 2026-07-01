# ════════════════════════════════════
#  下一帧 — 仅启动前端
#  运行: .\start-frontend.ps1
# ════════════════════════════════════

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "`n  📝 下一帧 v1.8 — 前端界面`n" -ForegroundColor Green

if (-not (Test-Path "frontend\node_modules")) {
    Write-Host "  ⚠️  依赖缺失，正在安装…" -ForegroundColor Yellow
    Set-Location frontend; npm install 2>&1 | Out-Null; Set-Location $root
}

Write-Host "  🚀 前端启动 → http://127.0.0.1:5173" -ForegroundColor Green
Write-Host "  ⚠️  请确保后端已启动 (http://127.0.0.1:8000)" -ForegroundColor Gray
Write-Host ""

Set-Location frontend
npx vite --port 5173 --open
