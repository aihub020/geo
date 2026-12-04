# 本地一键秒启热更新脚本（单终端静默后台启动：零多余弹窗、零 Docker 打包、改代码 1 秒生效）
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$LogsDir = Join-Path $RepoRoot "data\logs"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$VenvAlembic = Join-Path $RepoRoot ".venv\Scripts\alembic.exe"
$VenvHueyConsumer = Join-Path $RepoRoot ".venv\Scripts\huey_consumer.exe"

Write-Host "=== 工业 B2B GEO 工作台 · 本地秒级热更新启动 ===" -ForegroundColor Cyan

if (-not (Test-Path $VenvPython)) {
    Write-Error "未找到本地虚拟环境 $VenvPython，请先创建 .venv。"
    exit 1
}

function Test-PortInUse([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return $null -ne $conn
}

if (Test-PortInUse 8000) {
    Write-Host "[提示] 8000 端口已被占用（若之前开着旧调试进程，可先运行 .\dev_stop.ps1；若开着 Docker，可执行 docker compose stop）。" -ForegroundColor Yellow
    exit 1
}
if (Test-PortInUse 5173) {
    Write-Host "[提示] 5173 端口已被占用，请先运行 .\dev_stop.ps1 释放端口。" -ForegroundColor Yellow
    exit 1
}

New-Item -ItemType Directory -Force -Path $LogsDir | Out-Null
$BackendOutLog = Join-Path $LogsDir "backend.out.log"
$BackendErrLog = Join-Path $LogsDir "backend.err.log"
$HueyOutLog = Join-Path $LogsDir "huey.out.log"
$HueyErrLog = Join-Path $LogsDir "huey.err.log"
$FrontendOutLog = Join-Path $LogsDir "frontend.out.log"
$FrontendErrLog = Join-Path $LogsDir "frontend.err.log"

# 1. 自动执行本地 SQLite 结构迁移（秒级完成）
Write-Host "[1/4] 正在检查并同步本地数据库结构 (data/geo.db)..." -ForegroundColor Green
Push-Location $BackendDir
try {
    & $VenvAlembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head 执行失败" }
} finally {
    Pop-Location
}

# 2. 静默后台启动后端热更新服务（不弹多余黑框）
Write-Host "[2/4] 正在后台启动后端热更新服务 (http://127.0.0.1:8000)..." -ForegroundColor Green
$BackendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" `
    -WorkingDirectory $BackendDir `
    -WindowStyle Hidden `
    -RedirectStandardOutput $BackendOutLog `
    -RedirectStandardError $BackendErrLog `
    -PassThru

# 3. 静默后台启动 Huey 异步队列消费者
Write-Host "[3/4] 正在后台启动 Huey 异步任务队列..." -ForegroundColor Green
$HueyProc = Start-Process -FilePath $VenvHueyConsumer `
    -ArgumentList "app.tasks.huey_app.huey", "-w", "2" `
    -WorkingDirectory $BackendDir `
    -WindowStyle Hidden `
    -RedirectStandardOutput $HueyOutLog `
    -RedirectStandardError $HueyErrLog `
    -PassThru

# 4. 静默后台启动前端 Vite 热更新服务（不弹多余黑框）
Write-Host "[4/4] 正在后台启动前端 Vite 热更新服务 (http://localhost:5173)..." -ForegroundColor Green
$FrontendProc = Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c", "npm run dev" `
    -WorkingDirectory $FrontendDir `
    -WindowStyle Hidden `
    -RedirectStandardOutput $FrontendOutLog `
    -RedirectStandardError $FrontendErrLog `
    -PassThru

$PidFile = Join-Path $RepoRoot ".dev_pids.json"
@{
    backend_pid = $BackendProc.Id
    huey_pid = $HueyProc.Id
    frontend_pid = $FrontendProc.Id
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

# 轮询等待端口就绪（最多 10 秒）
$deadline = (Get-Date).AddSeconds(10)
while ((Get-Date) -lt $deadline) {
    if ((Test-PortInUse 8000) -and (Test-PortInUse 5173)) { break }
    Start-Sleep -Milliseconds 300
}

if (-not (Test-PortInUse 8000) -or -not (Test-PortInUse 5173)) {
    Write-Host "[警告] 部分端口尚未就绪，请检查日志：$LogsDir" -ForegroundColor Yellow
} else {
    Write-Host ""
    Write-Host "秒启完成（零多余弹窗）！请直接在浏览器打开：" -ForegroundColor Cyan
    Write-Host "  工作台前端：http://localhost:5173" -ForegroundColor White
    Write-Host "  后端接口文档：http://127.0.0.1:8000/docs" -ForegroundColor White
}
Write-Host "运行日志目录：$LogsDir" -ForegroundColor DarkGray
Write-Host "停止服务请运行：.\dev_stop.ps1" -ForegroundColor DarkGray
