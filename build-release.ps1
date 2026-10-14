<#
.SYNOPSIS
    Build the portable Windows release of NextFrame.

.DESCRIPTION
    Produces a self-contained folder that runs on a Windows machine with no
    Python, Node.js or pip install:

        release/NextFrame-<version>-win64/
          NextFrame.exe      double-click this
          _internal/         bundled Python runtime, dependencies, prebuilt UI

    On first launch the app creates .env, projects/ and logs/ beside the exe,
    so the whole folder can be moved or zipped as one unit.

    Steps: build shared/ -> build frontend/ -> warm the tiktoken cache ->
    freeze with PyInstaller -> assemble + zip.

.PARAMETER SkipFrontend
    Reuse the existing frontend/dist instead of rebuilding it.

.PARAMETER NoZip
    Leave the release folder in place without creating a .zip.

.PARAMETER OutDir
    Release output root. Defaults to <repo>/release.

.EXAMPLE
    pwsh -File build-release.ps1

.EXAMPLE
    pwsh -File build-release.ps1 -SkipFrontend -NoZip
#>
[CmdletBinding()]
param(
    [switch]$SkipFrontend,
    [switch]$NoZip,
    [string]$OutDir
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Root = $PSScriptRoot
$Python = Join-Path $Root 'server\.venv\Scripts\python.exe'
$BuildDir = Join-Path $Root 'build'
$PyiDist = Join-Path $BuildDir 'pyi-dist'
$PyiWork = Join-Path $BuildDir 'pyi-work'
$Spec = Join-Path $Root 'packaging\nextframe.spec'

function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "=== $Text ===" -ForegroundColor Cyan
}

function Assert-Command([string]$Name, [string]$Hint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "找不到 '$Name'。$Hint"
    }
}

# ── Preflight ────────────────────────────────────────────────────────────────
Write-Step '检查构建环境'

if (-not (Test-Path $Python)) {
    throw "找不到后端虚拟环境：$Python`n请先在 server/ 下创建 .venv 并安装 requirements.txt。"
}

Assert-Command 'node' '请安装 Node.js 20+（仅构建时需要，发行版运行时不需要）。'
Assert-Command 'npm' '请安装 Node.js 20+（仅构建时需要，发行版运行时不需要）。'

$pyinstallerVersion = & $Python -m PyInstaller --version 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "未安装 PyInstaller。请运行：`n  & '$Python' -m pip install pyinstaller"
}

# A running instance keeps DLLs inside the previous release folder open, which
# surfaces much later as an opaque "file is being used by another process".
$running = Get-Process -Name 'NextFrame' -ErrorAction SilentlyContinue
if ($running) {
    $pids = ($running | ForEach-Object { $_.Id }) -join ', '
    throw "检测到 NextFrame 正在运行（PID: $pids）。`n请先关闭它再构建 —— 运行中的程序会占用 release 目录里的 DLL，导致复制失败。"
}

$version = (Get-Content (Join-Path $Root 'package.json') -Raw | ConvertFrom-Json).version
if (-not $version) { throw '无法从 package.json 读取版本号。' }

# A version like "0.3.0-beta" is fine in a folder name; strip anything a
# filesystem would object to.
$versionSlug = ($version -replace '[^\w\.\-]', '-')
$ReleaseName = "NextFrame-$versionSlug-win64"
$ReleaseRoot = if ($OutDir) { $OutDir } else { Join-Path $Root 'release' }
$ReleaseDir = Join-Path $ReleaseRoot $ReleaseName

Write-Host "版本      : $version"
Write-Host "发行目录  : $ReleaseDir"
Write-Host "Python    : $Python"
Write-Host "PyInstaller: $pyinstallerVersion"

# ── 1. shared ────────────────────────────────────────────────────────────────
# Must come first: frontend imports @nextframe/shared, which resolves through
# shared/dist. A stale dist silently ships a frontend missing newer API methods.
Write-Step '构建 shared'
Push-Location (Join-Path $Root 'shared')
try {
    & npx tsc
    if ($LASTEXITCODE -ne 0) { throw 'shared 构建失败。' }
}
finally { Pop-Location }
Write-Host 'shared/dist 已更新'

# ── 2. frontend ──────────────────────────────────────────────────────────────
Write-Step '构建 frontend'
if ($SkipFrontend) {
    if (-not (Test-Path (Join-Path $Root 'frontend\dist\index.html'))) {
        throw '-SkipFrontend 已指定，但 frontend/dist 不存在。'
    }
    Write-Host '已跳过（复用现有 frontend/dist）'
}
else {
    Push-Location (Join-Path $Root 'frontend')
    try {
        # `npm run build` runs `tsc -b && vite build`, so type errors fail the
        # release instead of shipping a bundle with a broken API surface.
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw 'frontend 构建失败。' }
    }
    finally { Pop-Location }
}

# ── 3. tiktoken vocabulary ───────────────────────────────────────────────────
Write-Step '预热 tiktoken 词表'
& $Python (Join-Path $Root 'packaging\seed_tiktoken_cache.py')
if ($LASTEXITCODE -ne 0) { throw 'tiktoken 词表预热失败。' }

# ── 4. freeze ────────────────────────────────────────────────────────────────
Write-Step 'PyInstaller 打包'
Remove-Item -Recurse -Force $PyiDist -ErrorAction SilentlyContinue
& $Python -m PyInstaller --noconfirm --clean `
    --distpath $PyiDist --workpath $PyiWork $Spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 打包失败。' }

$frozen = Join-Path $PyiDist 'NextFrame'
if (-not (Test-Path (Join-Path $frozen 'NextFrame.exe'))) {
    throw "打包结果中没有 NextFrame.exe：$frozen"
}

# ── 5. assemble ──────────────────────────────────────────────────────────────
Write-Step '组装发行目录'
Remove-Item -Recurse -Force $ReleaseDir -ErrorAction SilentlyContinue
if (Test-Path $ReleaseDir) {
    throw "无法清空旧发行目录（可能仍有程序占用其中的文件）：`n  $ReleaseDir"
}
New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null
Copy-Item (Join-Path $frozen '*') $ReleaseDir -Recurse -Force

$readme = @"
下一帧 · NextFrame  $version
======================================

免安装版。目标电脑不需要装 Python 或 Node.js。

【怎么用】

  1. 双击 NextFrame.exe
  2. 稍等 2~4 秒，浏览器会自动打开 http://127.0.0.1:8001
  3. 点右下角 ⚙️，在「🔌 LLM 连接」里填入 API Key / 地址 / 模型名
  4. 点「🔌 测试连接」验证，然后回到编辑器，按 F2 获取灵感

  首次启动自带一个示例项目「示例：夜航」，可以直接打开体验。

【怎么打开项目】

  启动页上点「📂 打开项目」，会弹出 Windows 原生的文件夹选择框，
  选中你的小说文件夹即可。也可以在下面直接粘贴/输入完整路径后回车。

  如果项目就放在本程序旁边的 projects\ 里，启动页的「默认项目目录」
  列表会直接列出来，点一下就能打开。最近打开过的项目在「最近项目」里。

【挂载运行：在其他软件里获取预测】

  只要本程序在运行，你就可以在任何文档工具（Word、记事本、Typora、
  Obsidian、VS Code…）里选中一段文字，按全局热键 F2，屏幕上会弹出
  一张置顶的悬浮预测卡，逐字流出 AI 续写建议。

  · 卡片只读不可复制——AI 的字不会自己进正文，看完自己手敲。
  · 按 Esc 或点卡片右上角 ✕ 关闭；拖标题栏可以移动。卡片会一直
    停留到手动关闭，不会自动消失。
  · 屏幕上常驻一颗 🪝 悬浮球：单击即触发预测（不用键盘），拖住可
    挪位置（会记住），右键隐藏；不想看到它可在设置里关闭。
  · 上下文来源三档可选：选中的文字 / 光标前文字（划线优先——有
    选区用选区，无选区从光标抓到文首，完成后光标精确回到原位）/
    当前文档全文（抓取时光标会落到文末，文档内容不受影响）。
  · 浏览器里开着本程序界面时按 F2，站内照常弹卡，挂载自动让位。
  · 没选中文字就按热键，只会短暂提示「未检测到选中文本」。
  · 热键、模式（续写/建议）、字数、是否存入 _提示记录\ 等都在
    设置面板的「🪝 挂载运行」里调整，保存后立即生效。
  · 原理是模拟一次 Ctrl+C 读取选中文本（随后恢复原剪贴板内容）；
    以管理员身份运行的目标软件可能收不到模拟按键。

【怎么退出程序】

  主程序没有窗口，所以退出有两个办法：

  1. 在网页界面右下角状态栏，点最右边的 ⏻ 按钮，再点一次「确认退出?」。
  2. 双击「控制台启动.bat」启动的话，直接关掉那个 cmd 窗口即可。

  如果网页已经关掉、又想退出程序：再双击一次 NextFrame.exe，
  浏览器会重新打开界面，然后按上面第 1 条退出。

【文件夹里都有什么】

  NextFrame.exe    主程序，双击启动（无窗口）
  控制台启动.bat   带 cmd 窗口启动，关窗口即退出，日志实时可见
  _internal/       内置的 Python 运行时和预构建界面，不要删改
  .env             API Key 等配置（首次启动后自动生成）
  projects/        你的作品（首次启动后自动生成）
  logs/            运行日志（首次启动后自动生成）

【注意事项】

  · 整个文件夹可以随便移动、复制或压缩备份。你的作品和配置都在
    文件夹里跟着走，换电脑时把整个文件夹拷过去即可。
  · 同一个文件夹不要同时开两份；重复双击只会把已打开的页面再打开一次。
  · 数据安全：projects/ 是你的全部作品，建议定期备份该目录。
    程序会每 30 分钟自动打包一份到 projects/<项目名>/_backups/。
  · API Key 以明文保存在 .env 里，分享文件夹前记得先删掉 .env。
  · 启动失败时先看 logs/nextframe.log 末尾的报错。

【改端口 / 换数据目录】（可选）

  启动前设置环境变量即可：

    NEXTFRAME_PORT=9000        改用 9000 端口
    NEXTFRAME_HOME=D:\我的小说  把 .env / projects / logs 放到别处

  在 PowerShell 里临时设置：
    `$env:NEXTFRAME_PORT = '9000'; .\NextFrame.exe

【卸载】

  直接删掉整个文件夹。程序不写注册表，也不往系统目录装东西。
"@
# Both side files are written with explicit encoding and CRLF line endings.
# Set-Content would inherit this script's own LF endings, and cmd.exe is only
# reliable with CRLF; the readme gets a BOM so Notepad always detects UTF-8.
$crlf = { param($text) ($text -replace "`r?`n", "`r`n") }

$readmePath = Join-Path $ReleaseDir '使用说明.txt'
[System.IO.File]::WriteAllText(
    $readmePath,
    (& $crlf $readme) + "`r`n",
    (New-Object System.Text.UTF8Encoding $true)
)

# Console launcher. NextFrame.exe is a windowed build with no window of its own,
# so users who want a visible cmd window (or just a familiar way to close the
# program) start this instead: it reuses the batch file's own console.
#
# ASCII ONLY, ON PURPOSE. cmd.exe reads a .bat by byte offset, so a UTF-8 file
# containing non-ASCII text desynchronises its line parsing — `echo` prefixes and
# `%~dp0` get eaten and the exe never launches. The Chinese guidance lives in the
# exe's own banner instead, which Python prints as UTF-8 after `chcp 65001`.
$consoleBat = @"
@echo off
chcp 65001 > nul
title NextFrame
cd /d "%~dp0"

"%~dp0NextFrame.exe" --console

echo.
echo [NextFrame] Stopped. Press any key to close this window.
pause > nul
"@
[System.IO.File]::WriteAllText(
    (Join-Path $ReleaseDir '控制台启动.bat'),
    (& $crlf $consoleBat) + "`r`n",
    [System.Text.Encoding]::ASCII
)

$sizeMb = [math]::Round(((Get-ChildItem $ReleaseDir -Recurse -File |
    Measure-Object -Property Length -Sum).Sum / 1MB), 1)
Write-Host "发行目录已生成：$ReleaseDir  ($sizeMb MB)"

# ── 6. zip ───────────────────────────────────────────────────────────────────
if (-not $NoZip) {
    Write-Step '压缩'
    $zip = Join-Path $ReleaseRoot "$ReleaseName.zip"
    Remove-Item -Force $zip -ErrorAction SilentlyContinue
    Compress-Archive -Path $ReleaseDir -DestinationPath $zip -CompressionLevel Optimal
    $zipMb = [math]::Round(((Get-Item $zip).Length / 1MB), 1)
    Write-Host "压缩包已生成：$zip  ($zipMb MB)"
}

Write-Step '完成'
Write-Host "版本        : $version"
Write-Host "发行目录    : $ReleaseDir"
if (-not $NoZip) { Write-Host "压缩包      : $zip" }
Write-Host ''
Write-Host '把这个文件夹（或 zip）拷到目标电脑，双击 NextFrame.exe 即可。' -ForegroundColor Green
