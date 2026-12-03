import asyncio
import json
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, List


class LiveLogHub:
    """Thread-safe real-time log hub with ring buffer for SSE streaming to the web CMD panel."""

    def __init__(self, maxlen: int = 400) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._logs: Deque[Dict[str, Any]] = deque(maxlen=maxlen)
        self._seq = 0

    def emit(self, tag: str, message: str, level: str = "info") -> Dict[str, Any]:
        ts = time.strftime("%H:%M:%S")
        with self._cond:
            self._seq += 1
            entry = {
                "seq": self._seq,
                "time": ts,
                "tag": tag.upper(),
                "level": level,
                "message": str(message),
            }
            self._logs.append(entry)
            self._cond.notify_all()
        return entry

    def recent(self, after_seq: int = 0) -> List[Dict[str, Any]]:
        with self._lock:
            return [e for e in self._logs if e["seq"] > after_seq]

    def clear(self) -> None:
        with self._lock:
            self._logs.clear()

    async def stream(self, last_seq: int = 0):
        """Async generator yielding SSE-formatted log events."""
        cursor = last_seq
        # Send existing buffered entries first
        initial = self.recent(cursor)
        for item in initial:
            cursor = item["seq"]
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

        while True:
            items = self.recent(cursor)
            if items:
                for item in items:
                    cursor = item["seq"]
                    yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
            else:
                await asyncio.sleep(0.3)


live_log = LiveLogHub()


def emit_log(tag: str, message: str, level: str = "info") -> None:
    live_log.emit(tag, message, level)
