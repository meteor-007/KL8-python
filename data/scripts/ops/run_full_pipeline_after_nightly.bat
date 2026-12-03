@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0..\.."

rem 2026-12-03: 流水线内部的自动同步保持关闭，改由本脚本收尾统一提交+SSH推送，
rem 避免"两次提交/两次推送"打架；SSH 部署钥已在仓库级配好(core.sshCommand)。
set "AUTO_GIT_SYNC=0"
set "AUTO_GIT_PUSH=0"
set "PYTHONIOENCODING=utf-8"

set "PY_CMD=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"

rem Wait until the nightly pipeline releases its lock (or its PID is gone).
:wait_lock
if not exist "storage\cache\nightly_run.lock" goto run
set "NSTATE=DEAD"
for /f %%p in ('powershell -NoProfile -Command "try{$j=Get-Content 'storage\cache\nightly_run.lock' -Raw|ConvertFrom-Json; if(Get-Process -Id $j.pid -ErrorAction SilentlyContinue){'ALIVE'}else{'DEAD'}}catch{'DEAD'}"') do set "NSTATE=%%p"
if /i "%NSTATE%"=="DEAD" goto run
timeout /t 15 /nobreak >nul
goto wait_lock

:run
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd"') do set "TODAY=%%i"
set "LOG=storage\logs\full_pipeline_%TODAY%.log"
if exist "storage\logs\full_pipeline_done.txt" del /q "storage\logs\full_pipeline_done.txt"

"%PY_CMD%" -u -m backend.pipeline.run_full_pipeline > "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
echo EXIT=%RC% > "storage\logs\full_pipeline_done.txt"
echo [PIPELINE] EXIT=%RC% 日志: %LOG%

rem ── 收尾：提交并 SSH 推送 ─────────────────────────────────────────
if not "%RC%"=="0" (
    echo [GIT] 流程非零退出（RC=%RC%），跳过提交推送
    exit /b %RC%
)
call :git_sync
exit /b %RC%

:git_sync
cd /d "%~dp0..\..\.."
git add -A
git -c user.name="k8-auto" -c user.email="k8-auto@local" commit -m "chore(auto): 每日自动同步 %TODAY%" >nul 2>&1
if errorlevel 1 (
    echo [GIT] 工作区无新增变更，直接推送已有提交
) else (
    echo [GIT] 已提交本次变更
)
git push origin HEAD 2>&1
if errorlevel 1 (
    echo [GIT] 推送失败：检查网络或 SSH 部署钥 ^(ssh -T git@github.com^)
) else (
    echo [GIT] 已通过 SSH 推送到 origin
)
exit /b 0