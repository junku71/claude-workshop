"""Position Guard: 보유 포지션의 청산 여부를 코드로 판단한다.

외부 의존성 없는 순수 함수만 제공한다 — 손절, 시간 제한, 트레일링 스탑을
순서대로 체크해 청산 사유가 있으면 ExitDecision을, 없으면 None을 반환한다.
"""

from __future__ import annotations

from datetime import datetime

from trading.models import ExitDecision, ExitReason, Position


def check_exit(
    position: Position,
    current_price: int,
    now: datetime | None = None,
) -> ExitDecision | None:
    """보유 포지션의 청산 여부를 판단한다.

    손절 -> 시간 제한 -> 트레일링 스탑 순서로 체크하며, 해당하는 조건이
    있으면 즉시 ExitDecision을 반환한다. 어느 조건에도 해당하지 않으면
    None을 반환한다.
    """
    strategy = position.strategy
    pnl_pct = (current_price - position.entry_price) / position.entry_price * 100

    if pnl_pct <= strategy.stop_pct:
        return ExitDecision(
            reason=ExitReason.STOP_LOSS,
            message=f"손절: 수익률 {pnl_pct:.2f}% <= 기준 {strategy.stop_pct:.2f}%",
            position=position,
            exit_price=current_price,
        )

    now = now or datetime.now()
    elapsed_min = (now - position.entry_time).total_seconds() / 60
    if elapsed_min >= strategy.max_hold_min:
        return ExitDecision(
            reason=ExitReason.TIME_LIMIT,
            message=f"시간 제한: 경과 {elapsed_min:.1f}분 >= 기준 {strategy.max_hold_min}분",
            position=position,
            exit_price=current_price,
        )

    peak_pnl_pct = (
        (position.high_water_mark - position.entry_price) / position.entry_price * 100
    )
    if peak_pnl_pct >= strategy.trailing_trigger_pct:
        drop_pct = (
            (position.high_water_mark - current_price) / position.high_water_mark * 100
        )
        if drop_pct >= strategy.trailing_stop_pct:
            return ExitDecision(
                reason=ExitReason.TRAILING_STOP,
                message=(
                    f"트레일링 스탑: 고점 대비 하락 {drop_pct:.2f}% "
                    f">= 기준 {strategy.trailing_stop_pct:.2f}%"
                ),
                position=position,
                exit_price=current_price,
            )

    return None
