"""키움증권 주식기본정보 조회(ka10001) - 단일 종목 REST 시세 조회.

조건검색 실시간(ka10173) 편입 이벤트에는 종목명/현재가/등락률/거래량이
포함되지 않는다(condition/client.py 참고). 이 모듈은 그 빠진 값을 채우기
위해 종목코드 하나로 REST 시세를 조회한다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

import config
import market.token as token

logger = logging.getLogger(__name__)

_http = httpx.Client(timeout=10.0)


@dataclass(frozen=True)
class Quote:
    stock_code: str
    stock_name: str | None
    current_price: int | None
    change_pct: float | None
    volume: int | None


def get_quote(stock_code: str) -> Quote | None:
    """ka10001(주식기본정보요청)로 종목 기본 시세를 조회한다.

    실패해도 예외를 던지지 않고 None을 반환한다 — 호출측(신호 저장 경로)이
    조회 실패로 인해 편입 이벤트 처리 자체를 망치지 않도록 항상 방어적으로
    동작한다.
    """
    try:
        tok = token.get_token()
        resp = _http.post(
            f"{config.BASE_URL}/api/dostk/stkinfo",
            json={"stk_cd": stock_code},
            headers={
                "Content-Type": "application/json;charset=UTF-8",
                "api-id": "ka10001",
                "authorization": f"Bearer {tok}",
            },
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        logger.warning("시세조회 실패: stock_code=%s", stock_code, exc_info=True)
        return None

    if data.get("return_code") not in (0, None):
        logger.warning("시세조회 실패: stock_code=%s msg=%s", stock_code, data.get("return_msg"))
        return None

    return Quote(
        stock_code=stock_code,
        stock_name=data.get("stk_nm") or None,
        current_price=_parse_magnitude(data.get("cur_prc")),
        change_pct=_parse_signed(data.get("flu_rt")),
        volume=_parse_magnitude(data.get("trde_qty")),
    )


def _parse_magnitude(raw: str | None) -> int | None:
    """가격/거래량 필드. 키움 응답의 +/- 접두는 등락방향 표시이지 값 자체의
    부호가 아니므로 절대값을 취한다."""
    if not raw:
        return None
    try:
        return abs(int(float(raw)))
    except ValueError:
        return None


def _parse_signed(raw: str | None) -> float | None:
    """등락률처럼 부호 자체가 의미(상승/하락)를 가지는 필드."""
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None
