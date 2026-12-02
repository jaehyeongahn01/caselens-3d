"""Global daily cap on chat (agent) requests, shared by all users. No per-IP limit. The count lives in memory, so a
service restart resets it. The day rolls over at 00:00 Korean time (UTC+9)."""
import datetime
from typing import Callable, Optional
KST = datetime.timezone(datetime.timedelta(hours=9))
def _now() -> datetime.datetime:
    return datetime.datetime.now(KST)
class DailyCap:
    def __init__(self, limit: int, now: Callable[[], datetime.datetime] = _now):
        self.limit, self._now = limit, now
        self.day: Optional[datetime.date] = None
        self.count = 0
    def _roll(self) -> datetime.datetime:
        now = self._now()
        if now.date() != self.day:
            self.day, self.count = now.date(), 0
        return now
    def try_take(self) -> bool:
        """Counts one request if the day's budget allows it. No await between check and increment, so it is race-free."""
        self._roll()
        if self.count >= self.limit:
            return False
        self.count += 1
        return True
    def seconds_to_reset(self) -> int:
        now = self._roll()
        nxt = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time(0), tzinfo=now.tzinfo)
        return max(1, int((nxt - now).total_seconds()))
    def message(self) -> str:
        return (f"오늘의 채팅 사용 한도(하루 전체 {self.limit}회)에 도달했습니다. 한국 시간 자정 이후에 다시 질문해 주세요. "
                "3D 뷰어와 MRI 보기 기능은 계속 사용할 수 있습니다.")
