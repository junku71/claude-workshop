"""분할매수(Split Buy) 로직.

1차 매수(TRANCHE1_BUY_RATIO 비율)를 신호 감지 즉시 실행하고, 목표가 매도
(Quick Target + Main Target) 주문을 등록한 뒤 2차 매수 대기 상태를 건다.
2차 매수는 TRANCHE2_TIMEOUT_SEC 이내에 풀백(TRANCHE2_PULLBACK_PCT) 또는
모멘텀(TRANCHE2_MOMENTUM_PCT) 조건을 충족할 때만 실행되며, 그 전에
타임아웃되면 1차 매수분만 유지한다.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

import config
import trading.order as order
import trading.orders as orders
from trading.models import Position, Strategy

logger = logging.getLogger(__name__)


def tranche1_quantity(current_price: int) -> int:
    """1차 매수 수량 = TRADE_AMOUNT * TRANCHE1_BUY_RATIO / current_price."""
    return int(config.TRADE_AMOUNT * config.TRANCHE1_BUY_RATIO / current_price)


def buy_tranche1(
    stock_code: str,
    stock_name: str,
    current_price: int,
    condition_name: str,
    strategy: Strategy,
    exchange: str = "KRX",
) -> Position:
    """신호 감지 시 1차 매수를 즉시 실행한다.

    시장가로 매수 체결 후 Quick Target + Main Target 지정가 매도 주문을
    등록하고, 분할매수 설정(_apply_split_buy)을 적용한 Position을 반환한다.
    주문 실패 시 orders.OrderError가 그대로 전파된다.
    """
    quantity = tranche1_quantity(current_price)
    order_no = orders.place_buy_order(stock_code, quantity, "3", None, exchange)

    position = Position(
        stock_code=stock_code,
        stock_name=stock_name,
        entry_price=current_price,
        quantity=quantity,
        entry_time=datetime.now(),
        condition_name=condition_name,
        strategy=strategy,
        exchange=exchange,
        order_no=order_no,
        high_water_mark=current_price,
        trade_id=str(uuid.uuid4()),
    )
    position = order.place_target_sell_orders(position)
    return _apply_split_buy(position)


def _apply_split_buy(position: Position) -> Position:
    """1차 매수 체결 후 2차 매수 대기 상태를 설정한다.

    SPLIT_TRADE_ENABLED가 아니면 그대로 반환한다 — 1차 매수 수량은 이미
    TRANCHE1_BUY_RATIO만큼만 매수됐지만, 분할매수 자체가 꺼져 있으면 2차
    매수도 시도하지 않는다.
    """
    if not config.SPLIT_TRADE_ENABLED:
        return position
    return replace(
        position,
        pending_tranche2=True,
        tranche2_deadline=datetime.now() + timedelta(seconds=config.TRANCHE2_TIMEOUT_SEC),
    )


def _try_tranche2_buy(
    position: Position, current_price: int, now: datetime | None = None
) -> Position | None:
    """2차 매수를 시도한다.

    풀백(TRANCHE2_PULLBACK_PCT) 또는 모멘텀(TRANCHE2_MOMENTUM_PCT) 조건을
    충족하면 나머지 예산으로 최유리지정가 추가매수하고, 평균단가를
    재계산한 뒤 2차 매수분에 대한 Quick/Main Target 매도 주문을 추가
    등록한다. TRANCHE2_TIMEOUT_SEC이 지나도록 조건이 안 오면 대기를
    해제한다(1차만 유지).

    Returns:
        - 대기 중이 아니거나 조건 미충족(대기 지속): None
        - 타임아웃/예산 부족(대기 해제): pending_tranche2=False로 갱신된 Position
        - 2차 매수 체결: 수량/평균단가/매도주문이 갱신된 Position
    """
    if not position.pending_tranche2:
        return None

    now = now or datetime.now()
    if position.tranche2_deadline is not None and now >= position.tranche2_deadline:
        logger.info("2차 매수 타임아웃, 1차만 유지: stock_code=%s", position.stock_code)
        return replace(position, pending_tranche2=False, tranche2_deadline=None)

    pnl_pct = (current_price - position.entry_price) / position.entry_price * 100
    pullback = pnl_pct <= config.TRANCHE2_PULLBACK_PCT
    momentum = pnl_pct >= config.TRANCHE2_MOMENTUM_PCT
    if not (pullback or momentum):
        return None

    tranche2_amount = config.TRADE_AMOUNT * (1 - config.TRANCHE1_BUY_RATIO)
    add_qty = int(tranche2_amount / current_price)
    if add_qty <= 0:
        logger.info("2차 매수 예산 부족(0주), 1차만 유지: stock_code=%s", position.stock_code)
        return replace(position, pending_tranche2=False, tranche2_deadline=None)

    try:
        orders.place_buy_order(position.stock_code, add_qty, "6", None, position.exchange)
    except orders.OrderError:
        logger.error("2차 매수 주문 실패: stock_code=%s", position.stock_code, exc_info=True)
        return None

    total_qty = position.quantity + add_qty
    new_entry_price = round(
        (position.entry_price * position.quantity + current_price * add_qty) / total_qty
    )

    updated = replace(
        position,
        entry_price=new_entry_price,
        quantity=total_qty,
        tranche_count=2,
        pending_tranche2=False,
        tranche2_deadline=None,
    )
    tranche2_fill = order.place_target_sell_orders(replace(updated, quantity=add_qty))
    updated = replace(updated, sell_orders=tranche2_fill.sell_orders)

    logger.info(
        "2차 매수 체결: stock_code=%s 추가수량=%d 평단가=%d 총수량=%d",
        position.stock_code,
        add_qty,
        new_entry_price,
        total_qty,
    )
    return updated
