"""키움증권 조건검색(HTS 조건식) 실시간 WebSocket 클라이언트.

연결 흐름: WebSocket 연결 -> LOGIN(토큰 인증) -> CNSRLST(등록된 조건식 목록
조회) -> CNSRREQ(search_type=1, 조건식 실시간 구독) -> 실시간 수신 루프.
편입(843=I)/이탈(843=D) 이벤트를 각각 on_entry/on_exit 콜백으로 전달한다.

키움 조건검색 WebSocket은 표준 WebSocket ping/pong이 아니라 애플리케이션
레벨 커스텀 PING(trnm="PING")을 쓴다. 그래서 websockets 라이브러리의 내장
ping은 꺼두고(ping_interval=None, ping_timeout=None), 이 클라이언트가 직접
유휴시간을 감시해 PING을 보내고 응답을 기다린다(듀얼 타임아웃).

이 클라이언트는 connect~subscribe까지의 초기 시퀀스가 끝난 뒤 listen()
하나만 수신 스트림을 소비하는 구조를 전제로 한다. listen() 실행 중에
login()/list_conditions()/subscribe() 등 다른 요청-응답 메서드를 동시에
호출하면 응답 프레임이 서로 뒤바뀔 수 있으므로 피해야 한다.

자동 재연결이 필요하면 run() 대신 run_forever()를 쓴다. 연결이 끊길
때마다 connect~listen 전체 흐름을 처음부터 다시 수행하며, 지수 백오프
[0, 5, 10, 20, 40, 60]초로 재시도한다. 직전 연결이 5분 이상 유지되다
끊겼다면 안정 연결로 보고 백오프 카운터를 리셋하고, 연속 3회 이상
실패하면 notify_error 콜백을 호출한다.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import time
from dataclasses import asdict
from datetime import datetime
from typing import Any, Awaitable, Callable
from zoneinfo import ZoneInfo

import websockets
from websockets.exceptions import ConnectionClosed

import config
import market.quote
import market.token as token
from condition.models import Signal
from db import db as trading_db

logger = logging.getLogger(__name__)

_MOCK_WS_URL = "wss://mockapi.kiwoom.com:10000/api/dostk/websocket"
_REAL_WS_URL = "wss://api.kiwoom.com:10000/api/dostk/websocket"

# 키움 조건검색 실시간(REAL) 이벤트 values의 필드 ID.
# 주의: 키움 API 문서(ka10173) 기준 실시간 편입/이탈 이벤트에는 841/9001/843/
# 20/907만 포함되고, 302(종목명)·10(현재가)·12(등락률)·13(거래량)은 포함되지
# 않는다. 그래도 파서는 존재하면 채우고 없으면 None으로 두는 방식으로 동작해
# 향후 페이로드가 넓어져도 그대로 쓸 수 있다.
_FIELD_SEQ = "841"
_FIELD_STOCK_CODE = "9001"
_FIELD_STOCK_NAME = "302"
_FIELD_CURRENT_PRICE = "10"
_FIELD_CHANGE_PCT = "12"
_FIELD_VOLUME = "13"
_FIELD_IN_OUT = "843"
_FIELD_TIME = "20"
_FIELD_ORDER_SIDE = "907"

IN = "I"  # 편입
OUT = "D"  # 이탈 (키움 문서 기준 값은 'D'이다)

_IDLE_PROBE_SEC = 45.0
_PING_WAIT_SEC = 15.0

# 재연결 백오프. 인덱스=연속 실패 횟수(0부터), 리스트 끝을 넘어가면 마지막 값(60초)을 유지한다.
_BACKOFF_SCHEDULE_SEC = [0, 5, 10, 20, 40, 60]
# 이 시간 이상 연결이 유지됐다가 끊기면 "안정적으로 붙어있다 끊긴 것"으로 보고
# 재연결 실패 카운터를 리셋한다 (오래 잘 붙어있던 연결의 일시적 단절을 계속되는
# 장애로 취급해 백오프를 계속 키우지 않기 위함).
_STABLE_CONNECTION_SEC = 300.0
# 연속 실패가 이 횟수 이상이면 notify_error()로 알림을 보낸다.
_NOTIFY_AFTER_FAILURES = 3

Callback = Callable[[dict[str, Any]], "Awaitable[None] | None"]
ErrorCallback = Callable[[str], "Awaitable[None] | None"]


class KiwoomConditionClient:
    def __init__(
        self,
        on_entry: Callback | None = None,
        on_exit: Callback | None = None,
        notify_error: ErrorCallback | None = None,
    ) -> None:
        self._url = _MOCK_WS_URL if config.USE_MOCK else _REAL_WS_URL
        self._ws: websockets.ClientConnection | None = None
        self._lock = asyncio.Lock()
        self.on_entry = on_entry
        self.on_exit = on_exit
        self.notify_error = notify_error
        self._condition_name: str | None = None

    async def run(self, seq: str, stex_tp: str = "K") -> None:
        """connect -> login -> list_conditions -> subscribe -> listen을 순서대로 수행한다.
        연결이 끊기면 예외를 그대로 전파한다 (단발성 실행 — 재연결은 run_forever() 참고)."""
        await self.connect()
        await self.login()
        conditions = await self.list_conditions()
        name = dict(conditions).get(seq)
        if name is None:
            logger.warning("요청한 조건식 seq=%s가 목록에 없습니다: %s", seq, conditions)
        await self.subscribe(seq, stex_tp, condition_name=name)
        await self.listen()

    async def run_forever(self, seq: str, stex_tp: str = "K") -> None:
        """run()을 자동 재연결과 함께 계속 수행한다.

        연결이 끊길 때마다 connect -> login -> list_conditions -> subscribe ->
        listen 전체 흐름을 처음부터 다시 수행한다(run()이 이미 그렇게
        동작하므로 그대로 재사용). 재시도 간격은 지수 백오프
        [0, 5, 10, 20, 40, 60]초를 따르고, 그 이상은 60초를 유지한다.
        직전 연결이 5분(_STABLE_CONNECTION_SEC) 이상 유지되다 끊겼다면
        "안정적이었다"고 보고 연속 실패 카운터를 리셋한다. 연속 실패가
        3회(_NOTIFY_AFTER_FAILURES) 이상 쌓이면 notify_error()를 호출한다.
        이 메서드는 취소되기 전까지 반환하지 않는다.
        """
        consecutive_failures = 0
        while True:
            delay = _BACKOFF_SCHEDULE_SEC[min(consecutive_failures, len(_BACKOFF_SCHEDULE_SEC) - 1)]
            if delay > 0:
                logger.info("%.0f초 후 재연결 시도 (연속 실패 %d회)", delay, consecutive_failures)
                await asyncio.sleep(delay)

            connected_at = time.monotonic()
            try:
                logger.info("조건검색 WebSocket 연결 시도: seq=%s (연속 실패 %d회)", seq, consecutive_failures)
                await self.run(seq, stex_tp)
                # listen()은 정상 흐름에서 반환하지 않는(무한루프) 메서드라 여기 도달하면
                # 이례적인 상황이다. 예외가 아니므로 실패로 세지는 않되 다시 시도한다.
                logger.warning("listen()이 예외 없이 반환됨 - 재연결 절차를 다시 시작합니다")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                uptime_sec = time.monotonic() - connected_at
                logger.warning(
                    "조건검색 WebSocket 연결 끊김 (유지시간 %.0f초): %r", uptime_sec, exc
                )
                if uptime_sec >= _STABLE_CONNECTION_SEC:
                    logger.info(
                        "직전 연결이 %.0f초(%.1f분) 유지되다 끊겨 안정 연결로 판단, 재시도 카운터 리셋",
                        uptime_sec,
                        uptime_sec / 60,
                    )
                    consecutive_failures = 0
                consecutive_failures += 1
                logger.info("연속 실패 횟수: %d", consecutive_failures)
                if consecutive_failures >= _NOTIFY_AFTER_FAILURES:
                    await self._notify_error(
                        f"조건검색 WebSocket 연속 {consecutive_failures}회 재연결 실패 "
                        f"(seq={seq}): {exc!r}"
                    )
            finally:
                await self._safe_close(seq)

    async def _notify_error(self, message: str) -> None:
        logger.error(message)
        if self.notify_error is None:
            return
        try:
            await _maybe_await(self.notify_error(message))
        except Exception:
            logger.error("notify_error 콜백 실행 중 오류", exc_info=True)

    async def _safe_close(self, seq: str | None = None) -> None:
        try:
            await self.close(seq=seq)
        except Exception:
            logger.warning("재연결 전 정리(close) 중 오류", exc_info=True)

    async def connect(self) -> None:
        logger.info("키움 조건검색 WebSocket 연결: %s", self._url)
        self._ws = await websockets.connect(self._url, ping_interval=None, ping_timeout=None)

    async def close(self, seq: str | None = None) -> None:
        if self._ws is None:
            return
        if seq is not None:
            try:
                await self._send_raw({"trnm": "CNSRCLR", "seq": seq})
            except Exception:
                logger.warning("조건검색 실시간 해제(CNSRCLR) 전송 실패", exc_info=True)
        await self._ws.close()
        self._ws = None

    async def login(self) -> None:
        tok = await asyncio.to_thread(token.get_token)
        resp = await self._request({"trnm": "LOGIN", "token": tok})
        if resp.get("return_code") not in (0, None):
            raise RuntimeError(f"조건검색 WebSocket 로그인 실패: {resp.get('return_msg')}")
        logger.info("키움 조건검색 WebSocket 로그인 성공")

    async def list_conditions(self) -> list[tuple[str, str]]:
        resp = await self._request({"trnm": "CNSRLST"})
        if resp.get("return_code") not in (0, None):
            raise RuntimeError(f"조건식 목록 조회 실패: {resp.get('return_msg')}")

        conditions: list[tuple[str, str]] = []
        for item in resp.get("data", []):
            if isinstance(item, dict):
                conditions.append((str(item.get("seq", "")), str(item.get("name", ""))))
            else:
                seq, name = (list(item) + ["", ""])[:2]
                conditions.append((str(seq), str(name)))
        logger.info("조건식 목록 조회: %s", conditions)
        return conditions

    async def subscribe(self, seq: str, stex_tp: str = "K", condition_name: str | None = None) -> None:
        resp = await self._request(
            {"trnm": "CNSRREQ", "seq": seq, "search_type": "1", "stex_tp": stex_tp}
        )
        if resp.get("return_code") not in (0, None):
            raise RuntimeError(f"조건식 실시간 구독 실패(seq={seq}): {resp.get('return_msg')}")
        self._condition_name = condition_name
        logger.info("조건식 실시간 구독 시작: seq=%s stex_tp=%s name=%s", seq, stex_tp, condition_name)

    async def listen(self) -> None:
        """실시간 REAL 이벤트를 계속 수신하며 편입/이탈 콜백을 호출한다.
        연결이 끊기면 ConnectionClosed를 그대로 전파한다 (재연결 정책은 호출측 책임)."""
        if self._ws is None:
            raise RuntimeError("connect()를 먼저 호출해야 합니다")

        while True:
            msg = await self._recv_skip_ping()
            if msg.get("trnm") != "REAL":
                continue
            for item in msg.get("data", []):
                await self._dispatch(item.get("values", {}))

    async def _dispatch(self, values: dict[str, Any]) -> None:
        data = _parse_real_values(values)
        data["condition_name"] = self._condition_name
        in_out = data.get("in_out")
        if in_out == IN and self.on_entry is not None:
            await _maybe_await(self.on_entry(data))
        elif in_out == OUT and self.on_exit is not None:
            await _maybe_await(self.on_exit(data))
        else:
            logger.debug("처리되지 않은 편입/이탈 이벤트: in_out=%s data=%s", in_out, data)

    async def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            await self._send_raw(payload)
            return await self._recv_skip_ping()

    async def _send_raw(self, payload: dict[str, Any]) -> None:
        if self._ws is None:
            raise RuntimeError("connect()를 먼저 호출해야 합니다")
        await self._ws.send(json.dumps(payload, ensure_ascii=False))

    async def _recv_skip_ping(self) -> dict[str, Any]:
        """키움 커스텀 PING을 투명하게 처리(echo)하고, PING이 아닌 첫 메시지를 반환한다.

        _IDLE_PROBE_SEC 동안 아무 메시지도 없으면 PING을 보내 생존을 확인하고,
        그 후 _PING_WAIT_SEC 동안도 응답이 없으면 연결이 끊긴 것으로 판단한다.
        """
        if self._ws is None:
            raise RuntimeError("connect()를 먼저 호출해야 합니다")

        try:
            raw = await asyncio.wait_for(self._ws.recv(), timeout=_IDLE_PROBE_SEC)
        except asyncio.TimeoutError:
            logger.debug("%.0f초간 수신 없음, PING 전송", _IDLE_PROBE_SEC)
            await self._send_raw({"trnm": "PING"})
            try:
                raw = await asyncio.wait_for(self._ws.recv(), timeout=_PING_WAIT_SEC)
            except asyncio.TimeoutError:
                logger.warning("PING 응답이 %.0f초 내에 오지 않음, 연결 끊김으로 판단", _PING_WAIT_SEC)
                raise ConnectionClosed(None, None) from None

        msg = json.loads(raw)
        if msg.get("trnm") == "PING":
            await self._send_raw(msg)
            return await self._recv_skip_ping()
        return msg


async def _maybe_await(value: Any) -> None:
    if inspect.isawaitable(value):
        await value


def _parse_real_values(values: dict[str, Any]) -> dict[str, Any]:
    return {
        "seq": values.get(_FIELD_SEQ),
        "stock_code": values.get(_FIELD_STOCK_CODE),
        "stock_name": values.get(_FIELD_STOCK_NAME),
        "current_price": _to_int(values.get(_FIELD_CURRENT_PRICE)),
        "change_pct": _to_change_pct(values.get(_FIELD_CHANGE_PCT)),
        "volume": _to_int(values.get(_FIELD_VOLUME)),
        "in_out": values.get(_FIELD_IN_OUT),
        "time": values.get(_FIELD_TIME),
        "order_side": values.get(_FIELD_ORDER_SIDE),
    }


def _to_int(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _to_change_pct(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        return int(raw) / 1000
    except ValueError:
        return None


def _to_signal_time(raw: str | None) -> str:
    """필드 20(체결시간, HHMMSS)을 오늘 날짜(Asia/Seoul) 기준 ISO datetime으로
    변환한다. signals.signal_time이 timestamptz라 "152028" 같은 시각만
    있는 문자열은 그대로 저장할 수 없다."""
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    if raw and len(raw) == 6 and raw.isdigit():
        try:
            now = now.replace(hour=int(raw[0:2]), minute=int(raw[2:4]), second=int(raw[4:6]), microsecond=0)
        except ValueError:
            pass
    return now.isoformat()


def _build_signal(data: dict[str, Any], condition_name: str) -> Signal:
    return Signal(
        stock_code=data["stock_code"],
        stock_name=data.get("stock_name"),
        condition_name=condition_name,
        signal_price=data.get("current_price"),
        signal_change_pct=data.get("change_pct"),
        volume=data.get("volume"),
        signal_time=_to_signal_time(data.get("time")),
    )


def _enrich_with_quote(data: dict[str, Any]) -> dict[str, Any]:
    """조건검색 실시간 이벤트에 빠진 종목명/현재가/등락률/거래량을
    market.quote.get_quote()로 채운다. 이미 값이 있으면 그대로 두고,
    조회 자체가 실패하면(get_quote가 None 반환) data를 원본 그대로 반환한다.
    """
    if all(data.get(k) is not None for k in ("stock_name", "current_price", "change_pct", "volume")):
        return data

    quote = market.quote.get_quote(data["stock_code"])
    if quote is None:
        return data

    enriched = dict(data)
    if enriched.get("stock_name") is None:
        enriched["stock_name"] = quote.stock_name
    if enriched.get("current_price") is None:
        enriched["current_price"] = quote.current_price
    if enriched.get("change_pct") is None:
        enriched["change_pct"] = quote.change_pct
    if enriched.get("volume") is None:
        enriched["volume"] = quote.volume
    return enriched


async def save_signal_on_entry(data: dict[str, Any]) -> None:
    """on_entry 콜백: 편입 이벤트를 시세조회로 보강한 뒤 signals 테이블에 저장한다.

    시세조회(market.quote.get_quote)는 동기 HTTP 호출이라 asyncio.to_thread로
    스레드에 넘겨 실행한다 — 그래야 WebSocket 수신 루프(이벤트 루프)가 그
    호출이 끝날 때까지 멈추지 않는다. db.save_signal()은 이미 자체
    ThreadPoolExecutor로 비동기 처리되고 내부 예외를 전부 삼키므로(db.py
    참고) 그 자체로는 블로킹하지 않는다. 이 함수 전체를 try/except로 감싸서
    시세조회·조립 단계에서 무엇이 실패하든 예외가 listen() 루프까지
    전파되지 않게 한다.
    """
    try:
        condition_name = data.get("condition_name")
        if not condition_name:
            logger.warning("condition_name이 없어 신호 저장을 건너뜁니다: %s", data)
            return
        enriched = await asyncio.to_thread(_enrich_with_quote, data)
        signal = _build_signal(enriched, condition_name)
        trading_db.save_signal(asdict(signal))
    except Exception:
        logger.error("편입 신호 저장 준비 중 오류 (WebSocket 연결은 유지됨)", exc_info=True)
