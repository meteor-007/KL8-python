# -*- coding: utf-8 -*-
"""夜间流水线跨进程运行锁。

Windows 计划任务（run_nightly_daily.py）和 Web 后端内置调度器
（nightly_scheduler.py）都会在 22:00 触发同一条流水线。没有锁时两者会并发
改写开奖账本、Excel 与 scheduler_config.json。本模块用 O_EXCL 创建锁文件
实现原子抢占；超过 stale_hours 的锁视为崩溃残留，允许接管。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

from backend.utils.paths import get_cache_dir

LOCK_FILE = os.path.join(get_cache_dir(), "nightly_run.lock")
DEFAULT_STALE_HOURS = 2.0


def _read_lock() -> dict:
    try:
        with open(LOCK_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _is_fresh(info: dict, stale_hours: float) -> bool:
    started = info.get("started_at")
    if not started:
        return False
    try:
        dt = datetime.fromisoformat(str(started))
    except ValueError:
        return False
    return datetime.now() - dt < timedelta(hours=stale_hours)


def _pid_alive(pid) -> bool:
    """判断锁里记录的持有进程是否仍存在（识别崩溃/被强杀留下的残留锁）。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return True  # 查不到退出码时保守视为存活，宁可跳过也不误抢
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_nightly_lock(owner: str, stale_hours: float = DEFAULT_STALE_HOURS) -> tuple:
    """返回 (是否抢到锁, 说明)。已被其他实例持有时返回 False。"""
    os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
    payload = {
        "owner": owner,
        "pid": os.getpid(),
        "started_at": datetime.now().isoformat(timespec="seconds"),
    }
    for _ in range(2):
        try:
            fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            return True, "acquired"
        except FileExistsError:
            info = _read_lock()
            if _is_fresh(info, stale_hours):
                # 持锁进程若已不存在（崩溃/被强杀），锁属于残留，直接接管；
                # 否则会出现"锁里时间还新鲜、实际没人跑"的 2 小时假占用。
                holder_pid = info.get("pid")
                if holder_pid is not None and not _pid_alive(holder_pid):
                    try:
                        os.remove(LOCK_FILE)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        return False, "残留锁(持有进程已退出)无法清除，放弃本次执行"
                    continue
                return False, (
                    f"已有夜间流水线在运行 (owner={info.get('owner')}, "
                    f"pid={info.get('pid')}, started={info.get('started_at')})"
                )
            try:
                os.remove(LOCK_FILE)
            except FileNotFoundError:
                pass
            except OSError:
                return False, "残留锁无法清除，放弃本次执行"
    return False, "无法获取夜间流水线运行锁"


def release_nightly_lock(owner: str) -> None:
    info = _read_lock()
    if info.get("owner") != owner:
        return
    try:
        os.remove(LOCK_FILE)
    except FileNotFoundError:
        pass
    except OSError:
        pass
