"""매수 체결 직후 지정가 매도 주문(퀵타겟/메인타겟)을 등록하는 로직.

trading/orders.py의 저수준 주문 실행 함수(place_sell_order)를 사용해 익절
목표가 매도 주문 2건(퀵타겟 40%, 메인타겟 60%)을 등록하고, 등록된 주문번호를
Position.sell_orders에 반영한다. Position이 frozen dataclass이므로 새
Position 인스턴스를 반환한다.
"""

from __future__ import annotations

import logging

from dataclasses import replace

import trading.orders as orders
from trading.models import Position, SellOrder

logger = logging.getLogger(__name__)

QUICK_TARGET_QTY_RATIO = 0.4
QUICK_TARGET_PRICE_RATIO = 1.015
MAIN_TARGET_PRICE_RATIO = 1.025

# (미만 기준가, 호가 단위) — 마지막 구간(50만원 이상)은 1000원 단위.
_TICK_BRACKETS: tuple[tuple[int, int], ...] = (
    (2_000, 1),
    (5_000, 5),
    (20_000, 10),
    (50_000, 50),
    (200_000, 100),
    (500_000, 500),
)
_TICK_UNIT_ABOVE_500K = 1_000


def tick_price(price: float) -> int:
    """KRX 호가 단위에 맞춰 가격을 반올림한다."""
    unit = _TICK_UNIT_ABOVE_500K
    for threshold, bracket_unit in _TICK_BRACKETS:
        if price < threshold:
            unit = bracket_unit
            break
    return int(price / unit + 0.5) * unit


def place_target_sell_orders(position: Position) -> Position:
    """매수 체결 직후 퀵타겟/메인타겟 지정가 매도 주문을 등록한다.

    퀵타겟(수량 40%, 매입가*1.015)과 메인타겟(나머지 수량, 매입가*1.025)
    2건을 등록하고, 등록된 주문번호를 담은 새 Position을 반환한다. 개별
    주문 등록이 실패하면 로그만 남기고 나머지 주문 등록을 계속 진행한다
    (호출측이 손절 등으로 청산할 때는 position.sell_orders에 남은 주문만
    취소 대상이 되므로, 실패한 주문은 애초에 목록에 들어가지 않는다).
    """
    quantity = position.quantity
    entry_price = position.entry_price

    quick_qty = int(quantity * QUICK_TARGET_QTY_RATIO)
    main_qty = quantity - quick_qty

    plan: list[tuple[int, int]] = []
    if quick_qty > 0:
        plan.append((quick_qty, tick_price(entry_price * QUICK_TARGET_PRICE_RATIO)))
    if main_qty > 0:
        plan.append((main_qty, tick_price(entry_price * MAIN_TARGET_PRICE_RATIO)))

    new_sell_orders = list(position.sell_orders)
    for qty, price in plan:
        try:
            order_no = orders.place_sell_order(
                position.stock_code, qty, "0", price, position.exchange
            )
        except orders.OrderError:
            logger.error(
                "목표가 매도 주문 등록 실패: stock_code=%s qty=%d price=%d",
                position.stock_code,
                qty,
                price,
                exc_info=True,
            )
            continue
        new_sell_orders.append(
            SellOrder(stock_code=position.stock_code, quantity=qty, order_no=order_no, price=price)
        )

    return replace(position, sell_orders=tuple(new_sell_orders))
