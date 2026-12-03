@echo off
chcp 65001 > nul
setlocal
set "RC=0"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd"') do set "TODAY=%%i"
call :git_sync
exit /b 0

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