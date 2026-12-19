# -*- coding: utf-8 -*-
"""
nightly_scheduler.py — 开奖后自动流水线调度器 (Nightly / Post-Draw Scheduler)
====================================================================================
v6 契约:
  1. 定时（默认 22:00）或手动触发 → backend.pipeline.run_nightly_pipeline
  2. 流水线：同步开奖 → 自动跑非点位预测模块 → 汇总；点位类跳过待手工
  3. 开箱即用：随 Web 后端自启守护线程；提供状态 API 与一键触发
"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import time
import json
import threading
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List

_PROJ_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_BACKEND_DIR = os.path.join(_PROJ_DIR, "backend")
for _p in [_BACKEND_DIR, _PROJ_DIR]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

from utils.paths import get_python_runner

SCHEDULER_CONFIG_FILE = os.path.join(_PROJ_DIR, "backend", "config", "scheduler_config.json")
os.makedirs(os.path.dirname(SCHEDULER_CONFIG_FILE), exist_ok=True)

# 调度器自述日志：Windows 服务没有控制台，print 会丢失，落盘才能事后复盘。
SCHEDULER_LOG_FILE = os.path.join(_PROJ_DIR, "storage", "logs", "nightly_scheduler.log")


def _log(message: str, level: str = "INFO") -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [{level}] {message}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        os.makedirs(os.path.dirname(SCHEDULER_LOG_FILE), exist_ok=True)
        with open(SCHEDULER_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


class NightlyScheduler:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._init_scheduler()
            return cls._instance

    def _init_scheduler(self):
        self.config = self._load_config()
        self.is_running_task = False
        self.last_run_date = self.config.get("last_run_date", "")
        self.last_status = self.config.get("last_status", "IDLE")
        self.last_message = self.config.get("last_message", "定时调度器已初始化就绪")
        self.last_finished_at = self.config.get("last_finished_at", "")
        self.recent_logs = []
        self._thread = None
        self._stop_event = threading.Event()
        self._retry_count = 0
        self._retry_day = ""
        self._last_attempt_at = None

    def _load_config(self) -> Dict[str, Any]:
        default_cfg = {
            "enabled": True,
            "target_time": "22:00",
            "retry_minutes": 5,
            "max_retries": 6,
            # 补跑：机器在 22:00 关机/休眠、或服务重启后，靠这两项把停摆的夜间任务补上。
            "catch_up_enabled": True,
            "catch_up_stale_hours": 26,
            "last_catchup_date": "",
            "last_run_date": "",
            "last_status": "IDLE",
            "last_message": "定时任务处于待命状态",
            "last_finished_at": ""
        }
        if os.path.exists(SCHEDULER_CONFIG_FILE):
            try:
                with open(SCHEDULER_CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    default_cfg.update(data)
            except Exception:
                pass
        return default_cfg

    def _save_config(self):
        try:
            with open(SCHEDULER_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"⚠️ 保存调度器配置失败: {e}")

    def _target_datetime(self, now: datetime) -> datetime:
        """当日 target_time 对应的精确时刻。"""
        target_str = str(self.config.get("target_time", "22:00"))
        th, tm = [int(x) for x in target_str.split(":")]
        return now.replace(hour=th, minute=tm, second=0, microsecond=0)

    def _hours_since_last_success(self) -> float:
        """距最近一次 SUCCESS 的小时数；没有可信成功记录时返回一个极大值。"""
        if str(self.last_status or "").upper() != "SUCCESS" or not self.last_finished_at:
            return 1e9
        try:
            finished = datetime.strptime(self.last_finished_at, "%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError):
            return 1e9
        return (datetime.now() - finished).total_seconds() / 3600.0

    def _due_run(self, now: datetime):
        """此刻是否该跑：返回 (是否执行, 是否补跑, 原因)。

        两条路径：
        1) 当日 target_time 之后、今天尚未成功 → 执行。判断放宽到"触发点之后的任意时刻"，
           这样 22:00 机器休眠/服务重启，22:40 或 23:30 醒来仍能补上当天的批。
        2) 当日 target_time 之前且长期停摆（默认 ≥26h 无 SUCCESS，与夜间 watchdog 同阈值）
           → 补跑。补跑不动 last_run_date，只记 last_catchup_date，保证当晚 22:00 仍按日执行，
           避免"白天补跑一次就把当晚开奖后的批吞掉"。
        """
        if not self.config.get("enabled", True):
            return False, False, ""
        today_str = now.strftime("%Y-%m-%d")
        if self.last_run_date == today_str:
            return False, False, ""

        target_today = self._target_datetime(now)
        if now >= target_today:
            return True, False, (
                f"已过当日 {self.config.get('target_time', '22:00')} 触发点且今日尚未成功运行"
                f"（last_run_date={self.last_run_date or '—'}）"
            )

        if not self.config.get("catch_up_enabled", True):
            return False, False, ""
        if self.config.get("last_catchup_date") == today_str:
            return False, False, ""
        threshold = float(self.config.get("catch_up_stale_hours", 26) or 26)
        age_hours = self._hours_since_last_success()
        if age_hours >= threshold:
            age_text = "无成功运行记录" if age_hours >= 1e8 else f"已 {age_hours:.1f}h 无成功夜间运行"
            return True, True, (
                f"{age_text}（阈值 {threshold:.0f}h，上次成功 {self.last_finished_at or '—'}），执行补跑"
            )
        return False, False, ""

    def get_next_run_time(self) -> str:
        """计算下一次 22:00 触发的时间戳字符串"""
        now = datetime.now()
        target_str = self.config.get("target_time", "22:00")
        th, tm = [int(x) for x in target_str.split(":")]
        target_today = now.replace(hour=th, minute=tm, second=0, microsecond=0)
        
        today_date_str = now.strftime("%Y-%m-%d")
        if now >= target_today or (self.last_run_date == today_date_str and self.last_status == "SUCCESS"):
            next_run = target_today + timedelta(days=1)
        else:
            next_run = target_today
        return next_run.strftime("%Y-%m-%d %H:%M:%S")

    def get_countdown_seconds(self) -> int:
        """计算距离下次运行的倒计时秒数"""
        next_run_str = self.get_next_run_time()
        next_dt = datetime.strptime(next_run_str, "%Y-%m-%d %H:%M:%S")
        diff = (next_dt - datetime.now()).total_seconds()
        return max(0, int(diff))

    def get_status(self) -> Dict[str, Any]:
        """获取当前调度器全面状态"""
        countdown = self.get_countdown_seconds()
        hours = countdown // 3600
        mins = (countdown % 3600) // 60
        secs = countdown % 60
        countdown_human = f"{hours:02d}小时 {mins:02d}分 {secs:02d}秒"
        age_hours = self._hours_since_last_success()

        return {
            "status": "ok",
            "enabled": self.config.get("enabled", True),
            "target_time": self.config.get("target_time", "22:00"),
            "is_running": self.is_running_task,
            "next_run_time": self.get_next_run_time(),
            "countdown_seconds": countdown,
            "countdown_human": countdown_human,
            "last_status": self.last_status,
            "last_message": self.last_message,
            "last_run_date": self.last_run_date,
            "last_finished_at": self.last_finished_at,
            "last_trigger": self.config.get("last_trigger", ""),
            "last_catchup_date": self.config.get("last_catchup_date", ""),
            "catch_up_enabled": self.config.get("catch_up_enabled", True),
            "catch_up_stale_hours": self.config.get("catch_up_stale_hours", 26),
            "hours_since_last_success": (None if age_hours >= 1e8 else round(age_hours, 2)),
            "recent_logs": self.recent_logs[-30:]
        }

    def start(self):
        """启动后台监视线程"""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="NightlySchedulerLoop", daemon=True)
        self._thread.start()
        _log(f"⏰ 夜间全自动定时调度线程已启动 (目标 {self.config.get('target_time', '22:00')}，"
             f"下次触发: {self.get_next_run_time()})")

    def stop(self):
        """停止后台监视线程"""
        self._stop_event.set()

    def trigger_now(self, async_mode: bool = True) -> Dict[str, Any]:
        """手动一键立即触发一次夜间全流程任务"""
        if self.is_running_task:
            return {"status": "error", "message": "夜间流水线任务正在执行中，请勿重复触发！"}

        if async_mode:
            threading.Thread(target=self._execute_pipeline, daemon=True).start()
            return {"status": "ok", "message": "夜间全自动推演任务已提交后台立即执行！"}
        else:
            return self._execute_pipeline()

    def _execute_pipeline(self, catch_up: bool = False) -> Dict[str, Any]:
        """执行夜间流水线核心任务（与 Windows 计划任务共用跨进程锁）。"""
        from backend.utils.nightly_lock import acquire_nightly_lock, release_nightly_lock

        owner = "web_scheduler"
        locked, lock_msg = acquire_nightly_lock(owner)
        if not locked:
            self.recent_logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] ⏭️ {lock_msg}")
            _log(f"⏭️ 跳过本次夜间任务：{lock_msg}", "WARN")
            return {"status": "SKIPPED", "message": lock_msg}

        self.is_running_task = True
        self.last_status = "RUNNING"
        self.last_message = "正在执行 22:00 夜间全自动闭环推演与自学习进化流水线..."
        self.config["last_status"] = self.last_status
        self.config["last_message"] = self.last_message
        self.config["last_started_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.config["last_trigger"] = "web_scheduler_catchup" if catch_up else "web_scheduler"
        self._save_config()
        self.recent_logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] 🚀 启动夜间全流程流水线任务")
        _log(f"🚀 启动夜间全流程流水线任务 (trigger={self.config['last_trigger']}, "
             f"pid={os.getpid()})")

        today_str = datetime.now().strftime("%Y-%m-%d")
        try:
            from backend.pipeline.run_nightly_pipeline import run_nightly_pipeline
            res = run_nightly_pipeline(verbose=True)
            if str(res.get("status", "")).upper() == "PENDING_DATA":
                # 开奖号还没发布：不算成功（不写 last_run_date），由 _loop 按 retry_minutes 重试。
                # 单独记状态，避免被误读成"模块执行失败"。
                self.last_status = "PENDING_DATA"
                self.last_message = str(res.get("message") or "开奖数据尚未发布，等待重试")
                self.config["last_status"] = self.last_status
                self.config["last_message"] = self.last_message
                self.config["last_finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self._save_config()
                self.recent_logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] ⏳ {self.last_message}")
                _log(f"⏳ {self.last_message}", "WARN")
                return res
            if str(res.get("status", "")).upper() != "SUCCESS":
                errs = res.get("errors") or []
                detail = "; ".join(
                    f"{e.get('label')}: {str(e.get('error'))[:120]}" for e in errs[:5]
                ) or "未知模块失败"
                raise RuntimeError(f"流水线内 {len(errs)} 个模块执行失败（{detail}）")
            now = datetime.now()
            elapsed = res.get("elapsed_seconds", 0)
            self.last_status = "SUCCESS"
            self.last_finished_at = now.strftime("%Y-%m-%d %H:%M:%S")
            if catch_up and now < self._target_datetime(now):
                # 补跑不算"今天这一批"：只记 last_catchup_date，当晚 22:00 仍要按日跑。
                self.config["last_catchup_date"] = now.strftime("%Y-%m-%d")
                self.last_message = (
                    f"✅ 夜间流水线补跑成功 (耗时: {elapsed}s)；"
                    f"当晚 {self.config.get('target_time', '22:00')} 仍将按日执行"
                )
            else:
                self.last_run_date = today_str
                self.config["last_run_date"] = self.last_run_date
                self.last_message = f"✅ 夜间流水线执行圆满成功 (耗时: {elapsed}s)！"
            self.config["last_status"] = self.last_status
            self.config["last_message"] = self.last_message
            self.config["last_finished_at"] = self.last_finished_at
            self._save_config()
            self.recent_logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] {self.last_message}")
            _log(self.last_message)
            return res
        except Exception as e:
            self.last_status = "FAILED"
            self.last_message = f"❌ 夜间流水线执行异常: {str(e)}"
            self.config["last_status"] = self.last_status
            self.config["last_message"] = self.last_message
            self.config["last_finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._save_config()
            self.recent_logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] {self.last_message}")
            _log(self.last_message, "ERROR")
            return {"status": "FAILED", "error": str(e)}
        finally:
            self.is_running_task = False
            release_nightly_lock(owner)

    def _loop(self):
        """后台轮询主循环：每轮从磁盘重读状态，避免与 Windows 计划任务重复执行。"""
        while not self._stop_event.is_set():
            try:
                if not self.is_running_task:
                    disk = self._load_config()
                    for key in ("enabled", "target_time", "retry_minutes", "max_retries",
                                "catch_up_enabled", "catch_up_stale_hours", "last_catchup_date"):
                        if key in disk:
                            self.config[key] = disk[key]
                    self.last_run_date = disk.get("last_run_date", self.last_run_date) or ""
                    self.last_status = disk.get("last_status", self.last_status) or ""
                    self.last_message = disk.get("last_message", self.last_message) or ""
                    self.last_finished_at = disk.get("last_finished_at", self.last_finished_at) or ""

                    now = datetime.now()
                    today_str = now.strftime("%Y-%m-%d")
                    if self._retry_day != today_str:
                        self._retry_day = today_str
                        self._retry_count = 0
                        self._last_attempt_at = None

                    should_run, is_catch_up, reason = self._due_run(now)
                    if should_run:
                        # 是否已有实例在跑由跨进程锁裁决（见 _execute_pipeline）；
                        # 这里只做"今天是否已完成"与失败重试节流。
                        if self._retry_count >= int(self.config.get("max_retries", 6)):
                            pass
                        elif self._last_attempt_at is not None and now < self._last_attempt_at + timedelta(
                                minutes=int(self.config.get("retry_minutes", 5))):
                            pass
                        else:
                            _log(f"⏰ [NightlyScheduler] {reason}，自动唤醒并启动夜间全流程！")
                            self._last_attempt_at = now
                            res = self._execute_pipeline(catch_up=is_catch_up)
                            if res.get("status") == "SUCCESS":
                                self._retry_count = 0
                            elif res.get("status") != "SKIPPED":
                                self._retry_count += 1
                                _log(f"❌ 本次夜间任务未成功（今日第 {self._retry_count} 次尝试）: "
                                     f"{res.get('error') or res.get('message') or res.get('status')}", "ERROR")
            except Exception as e:
                _log(f"⚠️ 调度器轮询发生异常: {e}", "ERROR")

            time.sleep(15)


# 全局单例
scheduler_instance = NightlyScheduler()
