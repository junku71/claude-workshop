"""키움증권 REST API 주문/잔고 실행 계층.

market/token.py, market/quote.py와 같은 스타일(동기 httpx.Client, 토큰은
market.token 공유 캐시 사용)을 따른다. 다만 이 모듈이 다루는 API(주문 실행,
잔고 조회)는 실패를 조용히 삼키면 실제 손실로 이어질 수 있으므로, 다른
모듈과 달리 실패 시 None을 반환하지 않고 OrderError를 던져 호출측이
명시적으로 처리하게 한다.

비동기 코드(main.py)에서는 `asyncio.to_thread(orders.place_sell_order, ...)`
형태로 감싸 호출한다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

import config
import market.token as token

logger = logging.getLogger(__name__)

_http = httpx.Client(timeout=10.0)


class OrderError(RuntimeError):
    pass


@dataclass(frozen=True)
class Holding:
    """kt00018(계좌평가잔고내역요청) 응답의 보유 종목 한 줄."""

    stock_code: str
    stock_name: str | None
    quantity: int
    current_price: int | None
    avg_price: int | None


@dataclass(frozen=True)
class OpenOrder:
    """ka10075(미체결요청) 응답의 미체결 주문 한 줄."""

    order_no: str
    stock_code: str
    quantity: int
    remaining_quantity: int
    price: int


def _parse_amount(raw: str | None) -> int | None:
    """가격/수량 필드. 키움 응답은 부호 포함 0-padding 문자열이지만, 이
    모듈에서 쓰는 값(보유수량, 현재가 등)은 항상 크기만 의미가 있으므로
    절대값을 취한다."""
    if raw is None or raw == "":
        return None
    try:
        return abs(int(raw))
    except ValueError:
        return None


def _strip_stock_prefix(raw: str | None) -> str:
    """kt00018 등 계좌 조회 응답의 종목코드는 '거래소구분 1자리 +
    종목코드 6자리'(예: A005930, 주식은 A) 형태다. 6자리 종목코드만 남긴다."""
    if not raw:
        return raw or ""
    if len(raw) > 6 and raw[0].isalpha():
        return raw[1:]
    return raw


def _looks_like_token_error(status_code: int, data: dict[str, Any]) -> bool:
    if status_code == 401:
        return True
    return_code = data.get("return_code")
    msg = str(data.get("return_msg") or "")
    if return_code not in (0, None) and ("token" in msg.lower() or "토큰" in msg or "인증" in msg):
        return True
    return False


def _call_api(api_id: str, url: str, body: dict[str, Any]) -> dict[str, Any]:
    """키움 REST API 표준 POST 호출. 토큰 만료/무효 응답 시 1회 재시도한다."""
    data: dict[str, Any] = {}
    for attempt in range(2):
        tok = token.get_token()
        resp = _http.post(
            f"{config.BASE_URL}{url}",
            json=body,
            headers={
                "Content-Type": "application/json;charset=UTF-8",
                "api-id": api_id,
                "authorization": f"Bearer {tok}",
            },
        )
        try:
            data = resp.json()
        except ValueError as exc:
            raise OrderError(
                f"{api_id} 응답을 JSON으로 파싱할 수 없습니다: {resp.text[:300]}"
            ) from exc

        if _looks_like_token_error(resp.status_code, data) and attempt == 0:
            token.force_refresh()
            continue
        return data

    return data


def place_buy_order(
    stock_code: str,
    quantity: int,
    trde_tp: str = "3",
    price: int | None = None,
    dmst_stex_tp: str = "KRX",
) -> str:
    """주식 매수주문(kt10000)을 실행하고 주문번호를 반환한다.

    trde_tp 기본값은 "3"(시장가) — 2차(tranche2) 추가매수는 즉시 체결이
    목적이라 시장가로 낸다. 실패 시 OrderError를 던진다.
    """
    return _place_order("kt10000", stock_code, quantity, trde_tp, price, dmst_stex_tp)


def place_sell_order(
    stock_code: str,
    quantity: int,
    trde_tp: str = "3",
    price: int | None = None,
    dmst_stex_tp: str = "KRX",
) -> str:
    """주식 매도주문(kt10001)을 실행하고 주문번호를 반환한다.

    trde_tp="0"(보통/지정가)이면 분할매도 목표가 주문, "3"(시장가)이면
    Position Guard의 즉시 청산(손절/시간제한/트레일링)에 쓰인다.
    """
    return _place_order("kt10001", stock_code, quantity, trde_tp, price, dmst_stex_tp)


def _place_order(
    api_id: str,
    stock_code: str,
    quantity: int,
    trde_tp: str,
    price: int | None,
    dmst_stex_tp: str,
) -> str:
    body = {
        "dmst_stex_tp": dmst_stex_tp,
        "stk_cd": stock_code,
        "ord_qty": str(quantity),
        "ord_uv": str(price) if price else "",
        "trde_tp": trde_tp,
        "cond_uv": "",
    }
    data = _call_api(api_id, "/api/dostk/ordr", body)
    order_no = data.get("ord_no")
    if data.get("return_code") not in (0, None) or not order_no:
        raise OrderError(
            f"주문 실패({api_id}): stock_code={stock_code} qty={quantity} "
            f"msg={data.get('return_msg')}"
        )
    return order_no


def cancel_order(
    order_no: str,
    stock_code: str,
    cncl_qty: str = "0",
    dmst_stex_tp: str = "KRX",
) -> None:
    """주식 취소주문(kt10003). cncl_qty="0"이면 잔량 전부 취소.

    이미 체결된 주문을 취소하려 하면 키움 측이 에러를 반환하는데, 호출측
    (main.py의 _cancel_sell_orders)이 이를 "이미 체결됐을 수 있음" 경고로
    다루므로 여기서는 그대로 OrderError를 던지기만 한다.
    """
    body = {
        "dmst_stex_tp": dmst_stex_tp,
        "orig_ord_no": order_no,
        "stk_cd": stock_code,
        "cncl_qty": cncl_qty,
    }
    data = _call_api("kt10003", "/api/dostk/ordr", body)
    if data.get("return_code") not in (0, None):
        raise OrderError(
            f"취소 주문 실패: order_no={order_no} stock_code={stock_code} "
            f"msg={data.get('return_msg')}"
        )


def get_balance(qry_tp: str = "1", dmst_stex_tp: str = "KRX") -> list[Holding]:
    """계좌평가잔고내역(kt00018)을 조회한다.

    API 호출/응답 자체가 실패하면 OrderError를 던진다 — "보유 종목이 없다"는
    정상 응답(빈 리스트)과 "조회 자체가 실패했다"를 호출측이 반드시
    구분해야 하기 때문이다(포지션은 있는데 빈 응답이 오면 토큰 갱신 중일
    가능성이 있어 동기화를 건너뛰어야 함 — main.py._sync_with_account 참고).
    """
    data = _call_api(
        "kt00018", "/api/dostk/acnt", {"qry_tp": qry_tp, "dmst_stex_tp": dmst_stex_tp}
    )
    if data.get("return_code") not in (0, None):
        raise OrderError(f"잔고 조회 실패: msg={data.get('return_msg')}")

    holdings = []
    for row in data.get("acnt_evlt_remn_indv_tot") or []:
        holdings.append(
            Holding(
                stock_code=_strip_stock_prefix(row.get("stk_cd")),
                stock_name=row.get("stk_nm") or None,
                quantity=_parse_amount(row.get("rmnd_qty")) or 0,
                current_price=_parse_amount(row.get("cur_prc")),
                avg_price=_parse_amount(row.get("pur_pric")),
            )
        )
    return holdings


def get_open_orders(
    stk_cd: str = "", trde_tp: str = "0", stex_tp: str = "0"
) -> list[OpenOrder]:
    """미체결 주문(ka10075)을 조회한다. 실패 시 OrderError."""
    all_stk_tp = "1" if stk_cd else "0"
    body: dict[str, Any] = {"all_stk_tp": all_stk_tp, "trde_tp": trde_tp, "stex_tp": stex_tp}
    if stk_cd:
        body["stk_cd"] = stk_cd
    data = _call_api("ka10075", "/api/dostk/acnt", body)
    if data.get("return_code") not in (0, None):
        raise OrderError(f"미체결 주문 조회 실패: msg={data.get('return_msg')}")

    orders = []
    for row in data.get("oso") or []:
        orders.append(
            OpenOrder(
                order_no=row.get("ord_no"),
                stock_code=row.get("stk_cd"),
                quantity=_parse_amount(row.get("ord_qty")) or 0,
                remaining_quantity=_parse_amount(row.get("oso_qty")) or 0,
                price=_parse_amount(row.get("ord_pric")) or 0,
            )
        )
    return orders
