# 一键关闭 dev_start.ps1 启动的本地调试服务
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidFile = Join-Path $RepoRoot ".dev_pids.json"

if (Test-Path $PidFile) {
    $data = Get-Content $PidFile -Raw | ConvertFrom-Json
    foreach ($procId in @($data.backend_pid, $data.huey_pid, $data.frontend_pid)) {
        if ($procId) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            Get-CimInstance Win32_Process -Filter "ParentProcessId=$procId" -ErrorAction SilentlyContinue | ForEach-Object {
                Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            }
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

# 兜底清理仍监听 8000 或 5173 的本地 node/python 进程（不碰 Docker）
foreach ($port in @(8000, 5173)) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        $owningPid = $_.OwningProcess
        if ($owningPid -gt 0) {
            # 停止主进程及子进程
            Get-CimInstance Win32_Process -Filter "ParentProcessId=$owningPid" -ErrorAction SilentlyContinue | ForEach-Object {
                Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            }
            Stop-Process -Id $owningPid -Force -ErrorAction SilentlyContinue
        }
    }
}
Get-Process python, node, uvicorn, huey_consumer -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -like "*GEO*" -or $_.CommandLine -like "*uvicorn*" -or $_.CommandLine -like "*vite*" -or $_.CommandLine -like "*huey_app*"
} | ForEach-Object {
    Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
}

Write-Host "已停止本地热更新前后端服务（8000 / 5173 端口已释放）。" -ForegroundColor Green
