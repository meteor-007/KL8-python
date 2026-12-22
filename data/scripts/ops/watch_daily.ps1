# KL8 数据就绪监测 —— Windows 计划任务入口（每 20 分钟一次）
$ErrorActionPreference = 'Continue'
$Root = 'C:\D-pan\Dpanqianyi\Python-Project\data'
Set-Location $Root
$env:PYTHONIOENCODING = 'utf-8'

# 运行窗口：13:00 - 21:40（脚本内部也会再判断一次，双保险）
$h = (Get-Date).Hour
if ($h -lt 13 -or $h -gt 21) { exit 0 }

python -u scripts\ops\daily_watch.py
exit $LASTEXITCODE
