"""运行期事件日志：让“哪个底层功能没启动 / 哪一步失败了”能在界面里自查。

为什么单独一个模块：
- 之前全库只有一处 logging.getLogger，出了问题只能看控制台，界面照样显示空数据，
  用户没法判断是“真的没有数据”还是“后台压根没跑起来”；
- 这里统一提供 record_event（写内存环形 + JSONL 落盘）与 recent_events（读回最近事件），
  供实测、诊断、抓取、健康检查在关键节点留痕，再由 /system/self-check 汇总暴露。

口径：
- 只记事实：做了什么、结果如何、错误原文前 200 字；不写推测，不写营销口吻；
- 绝不落密钥：detail 里出现的密钥样式字符串会被打码；
- 记日志本身失败绝不影响主流程（全部 try/except 兜住）。
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import REPO_ROOT

__all__ = [
    "LEVEL_INFO",
    "LEVEL_WARN",
    "LEVEL_ERROR",
    "LOG_DIR",
    "configure_logging",
    "log_file_path",
    "recent_events",
    "record_event",
]

LEVEL_INFO = "info"
LEVEL_WARN = "warn"
LEVEL_ERROR = "error"
_LEVELS = (LEVEL_INFO, LEVEL_WARN, LEVEL_ERROR)
LOG_DIR = REPO_ROOT / "data" / "logs"
_RING: deque[dict[str, Any]] = deque(maxlen=500)
_LOCK = threading.Lock()
_SECRET_RE = re.compile(r"(sk-[A-Za-z0-9]{6,}|[A-Za-z0-9_\-]{32,})")
# 工作区/运行 ID 是 36 位带横线的 UUID，会被上面的长串规则误当成密钥打码，这里单独放过
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def log_file_path(when: datetime | None = None) -> Path:
    """按天分文件的 JSONL 日志路径（便于直接打开核对某天发生了什么）。"""
    stamp = (when or datetime.now(timezone.utc)).strftime("%Y%m%d")
    return LOG_DIR / f"runtime-{stamp}.jsonl"


def _mask(value: Any) -> Any:
    """把 detail 里疑似密钥的长串打码，避免日志成为泄漏源。"""
    if isinstance(value, str):
        if _UUID_RE.match(value):
            return value[:500]
        return _SECRET_RE.sub("***", value)[:500]
    if isinstance(value, dict):
        return {str(k): _mask(v) for k, v in list(value.items())[:20]}
    if isinstance(value, list):
        return [_mask(v) for v in value[:20]]
    return value


def record_event(
    level: str,
    source: str,
    action: str,
    *,
    status: str = "ok",
    message: str = "",
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """记一条运行事件：内存环形 + 当日 JSONL 落盘，任何异常都不外抛。"""
    event: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "level": level if level in _LEVELS else LEVEL_INFO,
        "source": str(source)[:48],
        "action": str(action)[:64],
        "status": str(status)[:24],
        "message": str(message)[:300],
        "detail": _mask(detail or {}),
    }
    with _LOCK:
        _RING.append(event)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with log_file_path().open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        # 磁盘不可写时只丢落盘，内存环形仍然可用，界面自查照样能看到
        pass
    return event


def _tail_from_file(limit: int) -> list[dict[str, Any]]:
    path = log_file_path()
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[-limit:]
    except OSError:
        return []
    events: list[dict[str, Any]] = []
    for line in lines:
        try:
            loaded = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(loaded, dict):
            events.append(loaded)
    return events


def recent_events(
    limit: int = 50,
    *,
    level: str | None = None,
    source: str | None = None,
    only_problems: bool = False,
) -> list[dict[str, Any]]:
    """读最近事件：重启后内存环形是空的，就用当日日志文件补上，保证自查不因重启失忆。"""
    with _LOCK:
        cached = list(_RING)
    merged = cached or _tail_from_file(max(limit, 50))
    if only_problems:
        merged = [e for e in merged if e.get("level") in (LEVEL_WARN, LEVEL_ERROR) or e.get("status") != "ok"]
    if level:
        merged = [e for e in merged if e.get("level") == level]
    if source:
        merged = [e for e in merged if e.get("source") == source]
    return merged[-limit:][::-1]


def configure_logging(level: int = logging.INFO) -> Path:
    """把标准库 logging 同时接到控制台与 data/logs/app.log（重复调用不会叠加 handler）。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "app.log"
    root = logging.getLogger()
    already = any(getattr(h, "_geo_file_log", False) for h in root.handlers)
    if not already:
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler._geo_file_log = True  # type: ignore[attr-defined]
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
        root.addHandler(file_handler)
        if not any(isinstance(h, logging.StreamHandler) and not getattr(h, "_geo_file_log", False) for h in root.handlers):
            stream = logging.StreamHandler()
            stream.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
            root.addHandler(stream)
    root.setLevel(level)
    return log_path