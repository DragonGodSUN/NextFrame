# ═══════════════════════════════════════════
#  下一帧 — 一键启动 (前端 + 后端)
#  双击此文件或运行: .\start-all.ps1
# ═══════════════════════════════════════════

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "`n  📝 下一帧 v1.8 启动中…`n" -ForegroundColor Cyan

# ── Check Python venv ──
if (-not (Test-Path "server\.venv\Scripts\python.exe")) {
    Write-Host "  ⚠️  未找到 Python 虚拟环境，正在创建…" -ForegroundColor Yellow
    Set-Location server
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt 2>&1 | Out-Null
    Set-Location $root
    Write-Host "  ✅ Python 环境就绪" -ForegroundColor Green
}

# ── Check Node modules ──
if (-not (Test-Path "node_modules\.bin\concurrently.cmd")) {
    Write-Host "  ⚠️  Node 依赖缺失，正在安装…" -ForegroundColor Yellow
    npm install 2>&1 | Out-Null
    Write-Host "  ✅ Node 依赖就绪" -ForegroundColor Green
}

# ── Start both ──
Write-Host "  🚀 启动后端 (http://127.0.0.1:8001)" -ForegroundColor Blue
Write-Host "  🚀 启动前端 (http://127.0.0.1:5173)" -ForegroundColor Green
Write-Host ""

npm run dev
