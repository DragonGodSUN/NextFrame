# ════════════════════════════════════
#  下一帧 — 仅启动后端
#  运行: .\start-backend.ps1
# ════════════════════════════════════

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "`n  📝 下一帧 v1.8 — 后端服务`n" -ForegroundColor Cyan

if (-not (Test-Path "server\.venv\Scripts\python.exe")) {
    Write-Host "  ⚠️  未找到虚拟环境，正在创建…" -ForegroundColor Yellow
    Set-Location server
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt 2>&1 | Out-Null
    Set-Location $root
}

Write-Host "  🚀 后端启动 → http://127.0.0.1:8000" -ForegroundColor Blue
Write-Host "  📖 API 文档 → http://127.0.0.1:8000/docs" -ForegroundColor Gray
Write-Host ""

Set-Location server
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
