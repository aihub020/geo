@echo off
chcp 65001 >nul
title GEO 智能工作台一键启动器

echo =======================================================
echo          GEO 智能工作台 · 一键极速启动
echo =======================================================
echo.

:: 1. 检查并启动 Docker 后台支撑容器 (SearXNG / Changedetection / RSSHub)
echo [1/4] 检查并启动本地 Docker 支撑容器...
docker compose up -d searxng changedetection rsshub >nul 2>&1
if %errorlevel% neq 0 (
    echo [提示] Docker Desktop 未启动或运行失败，爬虫雷达将降级运行，不影响核心功能。
) else (
    echo [成功] Docker 支撑容器已就绪 (SearXNG:18080 / Changedetection:5000 / RSSHub:1200)
)
echo.

:: 2. 在新窗口启动后端 Python API 服务
echo [2/4] 启动后端 Python 核心服务 (端口: 8000)...
start "GEO 后端 API 服务" cmd /k "cd /d %~dp0backend && ..\.venv\Scripts\activate.bat && uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
echo [成功] 后端服务已在新窗口启动。
echo.

:: 3. 在新窗口启动 Huey 异步队列消费者
echo [3/4] 启动异步任务队列 (Huey)...
start "GEO 异步任务队列" cmd /k "cd /d %~dp0backend && ..\.venv\Scripts\activate.bat && huey_consumer app.tasks.huey_app.huey -w 2"
echo [成功] 异步队列已在新窗口启动。
echo.

:: 4. 在新窗口启动前端 Vite 工作台
echo [4/4] 启动前端工作台 (端口: 5173)...
start "GEO 前端工作台" cmd /k "cd /d %~dp0frontend && npm run dev"
echo [成功] 前端服务已在新窗口启动。
echo.

echo =======================================================
echo 服务启动完成！
echo 正在为您自动打开浏览器: http://localhost:5173
echo (若未自动弹出，请手动在浏览器输入 http://localhost:5173)
echo =======================================================
timeout /t 3 >nul
start http://localhost:5173

pause
