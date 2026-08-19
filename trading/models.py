"""trading 모듈에서 사용하는 불변 데이터 모델.

주문 실행, 포지션 관리, Position Guard(청산 판단)가 공통으로 참조하는
frozen dataclass들을 정의한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


@dataclass(frozen=True)
class Strategy:
    """조건식별 진입/청산 전략 파라미터.

    target_pct는 Position Guard(check_exit)가 직접 참조하지는 않지만,
    분할매도(익절) 주문 가격을 계산하는 데 필요해 여기 함께 보관한다.
    """

    target_pct: float
    stop_pct: float
    max_hold_min: int
    trailing_trigger_pct: float
    trailing_stop_pct: float


@dataclass(frozen=True)
class SellOrder:
    """체결 대기 중인 매도 주문(분할매도 목표가 주문) 하나."""

    stock_code: str
    quantity: int
    order_no: str
    price: int


@dataclass(frozen=True)
class Position:
    """보유 중인 포지션 하나를 나타내는 불변 값 객체.

    high_water_mark는 Position Guard가 트레일링 스탑을 계산하는 데 쓰이며,
    보유 중 갱신된 최고가를 담는다. sell_orders는 진입 직후 등록한 분할매도
    (퀵타겟/메인타겟) 주문 중 아직 체결되지 않은 것들이다 — 손절/시간제한/
    트레일링 청산 시 이 주문들을 먼저 취소해야 한다.
    """

    stock_code: str
    stock_name: str
    entry_price: int
    quantity: int
    entry_time: datetime
    condition_name: str
    strategy: Strategy
    exchange: str
    order_no: str
    high_water_mark: int
    trade_id: str
    sell_orders: tuple[SellOrder, ...] = ()
    pending_tranche2: bool = False
    tranche2_deadline: datetime | None = None
    tranche_count: int = 1


class ExitReason(Enum):
    STOP_LOSS = "stop_loss"
    TIME_LIMIT = "time_limit"
    TRAILING_STOP = "trailing_stop"
    TARGET = "target"


@dataclass(frozen=True)
class ExitDecision:
    """Position Guard의 청산 판단 결과.

    position/exit_price는 판단 시점의 포지션과 가격을 그대로 담아, 알림
    (notifier.notify_exit)이 매입가/청산가/손익을 추가 조회 없이 계산할 수
    있게 한다."""

    reason: ExitReason
    message: str
    position: Position
    exit_price: int
