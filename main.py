"""키움증권 AI 매매 시스템 엔트리포인트.

QuantTradingSystem이 전체 흐름을 오케스트레이션한다:
- condition/ (WebSocket 조건검색 편입 신호) -> agents/entry.py (AI 진입 판단)
- trading/position_guard.py (손절/시간제한/트레일링 청산 판단, 코드 기반)
- trading/orders.py (실제 주문 실행), trading/position_store.py (영속화)
- db.py / notifier/slack.py (기록·알림, 전부 best-effort)
"""

from __future__ import annotations

import asyncio
import logging
import signal as os_signal
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from zoneinfo import ZoneInfo

import agents.entry as entry_agent
import config
import market.quote as quote
import trading.orders as orders
import trading.position_store as position_store
from condition.client import KiwoomConditionClient
from condition.models import Signal
from db import db as trading_db
from notifier.slack import notifier
from trading.models import ExitDecision, ExitReason, Position, SellOrder, Strategy
from trading.position_guard import check_exit

logger = logging.getLogger(__name__)

# 시스템 전체 세션(WebSocket + 가드 루프) 재시작 백오프. 개별 조건검색
# WebSocket 재연결은 condition/client.py의 KiwoomConditionClient가 자체
# 처리하므로, 이 백오프는 그보다 상위 레벨(세션 전체가 죽었을 때) 재시도용.
_BACKOFF_SCHEDULE_SEC = [0, 5, 10, 20, 40, 60]
_STABLE_SESSION_SEC = 300.0
_MARKET_FORCE_CLOSE_TIME = dt_time(15, 20)


class QuantTradingSystem:
    # 동시에 실행되는 진입 에이전트 subprocess를 최대 2개로 제한한다
    # (agents/entry.py 자체에도 같은 세마포어가 있지만, 신호 처리 파이프라인
    # 상단에서도 명시적으로 제한해 대기 중인 _on_signal 태스크가 무한정
    # 쌓이지 않게 한다).
    _agent_sem = asyncio.Semaphore(2)

    def __init__(self) -> None:
        self._processing: set[str] = set()
        self._traded_today: set[str] = set()
        self._traded_date: date = date.today()
        self._stop = asyncio.Event()
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="qts-db")
        self._background_tasks: set[asyncio.Task] = set()
        self._condition_subscriptions: list[tuple[KiwoomConditionClient, str]] = []
        self._signal_count = 0
        self._exit_count = 0

    # ------------------------------------------------------------------
    # 신호 처리 (조건검색 편입 -> AI 진입 판단)
    # ------------------------------------------------------------------

    async def _handle_ws_entry(self, data: dict) -> None:
        """KiwoomConditionClient.on_entry 콜백. WS 수신 루프를 막지 않도록
        Signal 조립 + DB 저장까지만 동기적으로 하고, 실제 판단(_on_signal)은
        백그라운드 태스크로 넘긴다."""
        condition_name = data.get("condition_name")
        stock_code = data.get("stock_code")
        if not condition_name or not stock_code:
            logger.warning("condition_name/stock_code 누락, 신호를 무시합니다: %s", data)
            return

        signal = Signal(
            stock_code=stock_code,
            stock_name=data.get("stock_name"),
            condition_name=condition_name,
            signal_price=data.get("current_price"),
            signal_change_pct=data.get("change_pct"),
            volume=data.get("volume"),
            signal_time=_signal_time_now(data.get("time")),
        )
        self._signal_count += 1
        trading_db.save_signal(asdict(signal))

        task = asyncio.create_task(self._on_signal(signal))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    def _roll_traded_today_if_new_day(self) -> None:
        today = date.today()
        if today != self._traded_date:
            logger.info(
                "날짜가 바뀌어(%s -> %s) 당일 거래 기록을 초기화합니다",
                self._traded_date,
                today,
            )
            self._traded_today.clear()
            self._traded_date = today

    async def _on_signal(self, signal: Signal) -> None:
        self._roll_traded_today_if_new_day()

        if signal.stock_code in self._processing:
            logger.debug("이미 처리 중인 종목, 스킵: %s", signal.stock_code)
            return
        if signal.stock_code in self._traded_today:
            logger.debug("당일 이미 거래한 종목, 스킵: %s", signal.stock_code)
            return
        if len(position_store.load()) >= config.MAX_POSITIONS:
            logger.info("최대 보유 종목 수(%d) 도달, 스킵: %s", config.MAX_POSITIONS, signal.stock_code)
            return

        self._processing.add(signal.stock_code)
        try:
            if signal.stock_name is None or signal.signal_price is None:
                info = await asyncio.to_thread(quote.get_quote, signal.stock_code)
                if info is not None:
                    signal = replace(
                        signal,
                        stock_name=signal.stock_name or info.stock_name,
                        signal_price=(
                            signal.signal_price if signal.signal_price is not None else info.current_price
                        ),
                        signal_change_pct=(
                            signal.signal_change_pct
                            if signal.signal_change_pct is not None
                            else info.change_pct
                        ),
                        volume=signal.volume if signal.volume is not None else info.volume,
                    )

            strategy_params = config.get_condition_strategy(signal.condition_name)
            await asyncio.to_thread(notifier.notify_signal, signal)

            async with self._agent_sem:
                success, entry_position, agent_output = await entry_agent.call_entry_agent(
                    signal, strategy_params
                )

            if not success or entry_position is None:
                logger.info(
                    "매수 패스: stock_code=%s reason=%s", signal.stock_code, agent_output[:300]
                )
                await asyncio.to_thread(notifier.notify_skip, signal, agent_output)
                return

            await self._on_entry_success(entry_position, strategy_params, signal, agent_output)
        except Exception:
            logger.error("신호 처리 중 예외 발생: stock_code=%s", signal.stock_code, exc_info=True)
        finally:
            self._processing.discard(signal.stock_code)

    async def _on_entry_success(
        self, entry_position, strategy_params, signal: Signal, ai_summary: str
    ) -> None:
        strategy = Strategy(
            target_pct=strategy_params.target_pct,
            stop_pct=strategy_params.stop_pct,
            max_hold_min=strategy_params.max_hold_min,
            trailing_trigger_pct=(
                strategy_params.trailing_activate_pct
                if strategy_params.trailing_activate_pct is not None
                else config.TRAILING_ACTIVATE_PCT
            ),
            trailing_stop_pct=(
                strategy_params.trailing_drop_pct
                if strategy_params.trailing_drop_pct is not None
                else config.TRAILING_DROP_PCT
            ),
        )

        sell_orders = await self._place_split_sell_orders(
            entry_position.stock_code,
            entry_position.quantity,
            entry_position.entry_price,
            strategy_params.target_pct,
        )

        tranche2_pending = config.SPLIT_TRADE_ENABLED and config.TRANCHE1_BUY_RATIO < 1.0
        trade_id = str(uuid.uuid4())

        position = Position(
            stock_code=entry_position.stock_code,
            stock_name=entry_position.stock_name or signal.stock_name or entry_position.stock_code,
            entry_price=entry_position.entry_price,
            quantity=entry_position.quantity,
            entry_time=entry_position.entry_time,
            condition_name=entry_position.condition_name,
            strategy=strategy,
            exchange=entry_position.exchange,
            order_no=entry_position.order_no,
            high_water_mark=entry_position.high_water_mark,
            trade_id=trade_id,
            sell_orders=tuple(sell_orders),
            pending_tranche2=tranche2_pending,
            tranche2_deadline=(
                entry_position.entry_time + timedelta(seconds=config.TRANCHE2_TIMEOUT_SEC)
                if tranche2_pending
                else None
            ),
        )
        position_store.add(position)
        self._traded_today.add(position.stock_code)

        logger.info(
            "매수 체결: stock_code=%s qty=%d price=%d condition=%s",
            position.stock_code,
            position.quantity,
            position.entry_price,
            position.condition_name,
        )
        await asyncio.to_thread(notifier.notify_entry, position, ai_summary)
        self._executor.submit(self._record_trade, trade_id, position, strategy_params, sell_orders)

    def _record_trade(self, trade_id, position: Position, strategy_params, sell_orders: list) -> None:
        """DB 기록(fire-and-forget). db.py 자체도 내부적으로 fire-and-forget이지만,
        trades -> sell_orders 순서를 최대한 지키기 위해 한 워커 스레드 안에서 순차 호출한다."""
        trading_db.save_trade(
            {
                "id": trade_id,
                "stock_code": position.stock_code,
                "stock_name": position.stock_name,
                "entry_price": position.entry_price,
                "quantity": position.quantity,
                "entry_time": position.entry_time.isoformat(),
                "strategy_json": asdict(strategy_params),
                "exchange": position.exchange,
            }
        )
        if sell_orders:
            trading_db.save_sell_orders(
                trade_id,
                [
                    {"order_no": so.order_no, "quantity": so.quantity, "target_price": so.price}
                    for so in sell_orders
                ],
            )

    async def _place_split_sell_orders(
        self, stock_code: str, quantity: int, entry_price: int, target_pct: float
    ) -> list[SellOrder]:
        """진입 직후 익절(목표가) 매도 주문을 등록한다. SPLIT_TRADE_ENABLED면
        퀵타겟(작은 목표, 일부 수량)과 메인타겟(전략 목표가, 나머지 수량)
        2건으로 분할하고, 아니면 메인타겟 1건만 낸다."""
        if config.SPLIT_TRADE_ENABLED and quantity > 1:
            quick_qty = min(max(1, round(quantity * config.QUICK_TARGET_SELL_RATIO)), quantity - 1)
        else:
            quick_qty = 0
        main_qty = quantity - quick_qty

        plan: list[tuple[int, int]] = []
        if quick_qty > 0:
            plan.append((quick_qty, round(entry_price * (1 + config.QUICK_TARGET_PCT / 100))))
        if main_qty > 0:
            plan.append((main_qty, round(entry_price * (1 + target_pct / 100))))

        sell_orders: list[SellOrder] = []
        for qty, price in plan:
            try:
                order_no = await asyncio.to_thread(
                    orders.place_sell_order, stock_code, qty, "0", price
                )
                sell_orders.append(
                    SellOrder(stock_code=stock_code, quantity=qty, order_no=order_no, price=price)
                )
            except orders.OrderError:
                logger.error(
                    "익절 매도 주문 등록 실패: stock_code=%s qty=%d price=%d",
                    stock_code,
                    qty,
                    price,
                    exc_info=True,
                )
        return sell_orders

    async def _cancel_sell_orders(self, position: Position) -> None:
        for so in position.sell_orders:
            try:
                await asyncio.to_thread(
                    orders.cancel_order, so.order_no, position.stock_code, "0", position.exchange
                )
            except orders.OrderError:
                logger.warning(
                    "매도 주문 취소 실패(이미 체결됐을 수 있음): order_no=%s stock_code=%s",
                    so.order_no,
                    position.stock_code,
                    exc_info=True,
                )

    # ------------------------------------------------------------------
    # 헬스체크 루프
    # ------------------------------------------------------------------

    async def _health_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=600)
            except asyncio.TimeoutError:
                pass
            if self._stop.is_set():
                break

            position_count = len(position_store.load())
            logger.info(
                "헬스체크: 신호=%d건 청산=%d건 보유=%d종목",
                self._signal_count,
                self._exit_count,
                position_count,
            )
            notifier.notify_health(self._signal_count, self._exit_count, position_count)

    # ------------------------------------------------------------------
    # 포지션 가드 루프 (5초 간격)
    # ------------------------------------------------------------------

    async def _guard_loop(self) -> None:
        cycle = 0
        heartbeat_cycles = max(1, round(60 / config.GUARD_INTERVAL_SEC))
        while not self._stop.is_set():
            try:
                await self._guard_check()
            except Exception:
                logger.error("포지션 가드 체크 중 예외 발생", exc_info=True)

            cycle += 1
            if cycle % heartbeat_cycles == 0:
                logger.info(
                    "가드 루프 heartbeat: cycle=%d 보유=%d종목", cycle, len(position_store.load())
                )

            try:
                await asyncio.wait_for(self._stop.wait(), timeout=config.GUARD_INTERVAL_SEC)
            except asyncio.TimeoutError:
                pass

    async def _guard_check(self) -> None:
        now = datetime.now()
        if datetime.now(ZoneInfo("Asia/Seoul")).time() >= _MARKET_FORCE_CLOSE_TIME:
            await self._force_close_all()
            return

        await self._sync_with_account()

        for position in position_store.load():
            quote_data = await asyncio.to_thread(quote.get_quote, position.stock_code)
            if quote_data is None or quote_data.current_price is None:
                continue
            current_price = quote_data.current_price

            if current_price > position.high_water_mark:
                position_store.update_high_water_mark(position.stock_code, current_price)
                position = replace(position, high_water_mark=current_price)

            if position.pending_tranche2:
                updated = await self._try_tranche2_buy(position, current_price)
                if updated is not None:
                    position = updated

            decision = check_exit(position, current_price, now)
            if decision is not None:
                await self._execute_exit(position, decision, current_price)
                self._exit_count += 1

    async def _try_tranche2_buy(self, position: Position, current_price: int) -> Position | None:
        """분할매수 2차 진입. TRANCHE2_PULLBACK_PCT만큼 눌리거나
        TRANCHE2_MOMENTUM_PCT만큼 추가 상승하면 나머지 예산으로 추가매수하고,
        TRANCHE2_TIMEOUT_SEC이 지나도록 둘 다 안 오면 2차 매수를 포기한다."""
        now = datetime.now()
        if position.tranche2_deadline is not None and now >= position.tranche2_deadline:
            logger.info("2차 매수 타임아웃, 포기: stock_code=%s", position.stock_code)
            return self._update_stored_position(
                replace(position, pending_tranche2=False, tranche2_deadline=None)
            )

        change_pct = (current_price - position.entry_price) / position.entry_price * 100
        triggered = (
            change_pct <= config.TRANCHE2_PULLBACK_PCT or change_pct >= config.TRANCHE2_MOMENTUM_PCT
        )
        if not triggered:
            return None

        tranche2_amount = int(config.TRADE_AMOUNT * (1 - config.TRANCHE1_BUY_RATIO))
        add_qty = tranche2_amount // current_price
        if add_qty <= 0:
            logger.info("2차 매수 예산 부족(현재가 기준 0주), 포기: stock_code=%s", position.stock_code)
            return self._update_stored_position(
                replace(position, pending_tranche2=False, tranche2_deadline=None)
            )

        try:
            await asyncio.to_thread(
                orders.place_buy_order, position.stock_code, add_qty, "3", None, position.exchange
            )
        except orders.OrderError:
            logger.error("2차 매수 주문 실패: stock_code=%s", position.stock_code, exc_info=True)
            return None

        total_qty = position.quantity + add_qty
        new_avg_price = round(
            (position.entry_price * position.quantity + current_price * add_qty) / total_qty
        )

        await self._cancel_sell_orders(position)
        new_sell_orders = await self._place_split_sell_orders(
            position.stock_code, total_qty, new_avg_price, position.strategy.target_pct
        )

        updated = replace(
            position,
            entry_price=new_avg_price,
            quantity=total_qty,
            sell_orders=tuple(new_sell_orders),
            pending_tranche2=False,
            tranche2_deadline=None,
        )
        logger.info(
            "2차 매수 체결: stock_code=%s 추가수량=%d 평단가=%d 총수량=%d",
            position.stock_code,
            add_qty,
            new_avg_price,
            total_qty,
        )
        return self._update_stored_position(updated)

    @staticmethod
    def _update_stored_position(position: Position) -> Position:
        positions = [
            position if p.stock_code == position.stock_code else p for p in position_store.load()
        ]
        position_store.save(positions)
        return position

    # ------------------------------------------------------------------
    # 계좌 동기화 (분할매도 목표가 주문의 체결 여부는 push 알림이 없으므로
    # 계좌 잔고를 주기적으로 폴링해 감지한다)
    # ------------------------------------------------------------------

    async def _sync_with_account(self) -> None:
        positions = position_store.load()
        if not positions:
            return

        try:
            holdings = await asyncio.to_thread(orders.get_balance)
        except orders.OrderError:
            logger.warning("계좌 잔고 조회 실패, 이번 주기 동기화를 건너뜁니다", exc_info=True)
            return

        if not holdings:
            logger.warning(
                "보유 포지션(%d건)은 있는데 잔고 응답이 비어 있어 동기화를 건너뜁니다 "
                "(토큰 갱신 중일 수 있음)",
                len(positions),
            )
            return

        holding_by_code = {h.stock_code: h for h in holdings}

        for position in positions:
            holding = holding_by_code.get(position.stock_code)
            actual_qty = holding.quantity if holding is not None else 0

            if actual_qty == 0:
                await self._handle_full_fill(position)
            elif actual_qty < position.quantity:
                await self._handle_partial_fill(position, actual_qty)

    async def _handle_full_fill(self, position: Position) -> None:
        sold_qty = position.quantity
        _, filled = self._remove_filled_sell_orders(list(position.sell_orders), sold_qty)
        exit_price = self._weighted_avg_price(filled, sold_qty, fallback=position.high_water_mark)

        pnl_amount = (exit_price - position.entry_price) * sold_qty
        pnl_pct = (exit_price - position.entry_price) / position.entry_price * 100

        position_store.remove(position.stock_code)
        self._exit_count += 1
        logger.info(
            "전량 체결 감지(익절): stock_code=%s qty=%d 평균체결가=%d 손익=%d(%.2f%%)",
            position.stock_code,
            sold_qty,
            exit_price,
            pnl_amount,
            pnl_pct,
        )
        exit_decision = ExitDecision(
            reason=ExitReason.TARGET,
            message="분할매도 목표가 전량 체결",
            position=replace(position, quantity=sold_qty),
            exit_price=exit_price,
        )
        order_no = ",".join(so.order_no for so, _ in filled) or "-"
        await asyncio.to_thread(notifier.notify_exit, exit_decision, order_no)
        self._executor.submit(
            trading_db.save_exit,
            position.trade_id,
            exit_price,
            ExitReason.TARGET.value,
            pnl_amount,
            pnl_pct,
        )

    async def _handle_partial_fill(self, position: Position, actual_qty: int) -> None:
        sold_qty = position.quantity - actual_qty
        remaining, filled = self._remove_filled_sell_orders(list(position.sell_orders), sold_qty)
        exit_price = self._weighted_avg_price(filled, sold_qty, fallback=position.high_water_mark)
        pnl_amount = (exit_price - position.entry_price) * sold_qty

        self._update_stored_position(
            replace(position, quantity=actual_qty, sell_orders=tuple(remaining))
        )
        logger.info(
            "일부 체결 감지(익절): stock_code=%s 체결수량=%d 잔여수량=%d "
            "평균체결가=%d 실현손익=%d",
            position.stock_code,
            sold_qty,
            actual_qty,
            exit_price,
            pnl_amount,
        )

    @staticmethod
    def _weighted_avg_price(
        filled: list[tuple[SellOrder, int]], sold_qty: int, fallback: int
    ) -> int:
        if sold_qty <= 0 or not filled:
            return fallback
        total_amount = sum(order.price * qty for order, qty in filled)
        return round(total_amount / sold_qty)

    @staticmethod
    def _remove_filled_sell_orders(
        sell_orders: list[SellOrder], sold_qty: int
    ) -> tuple[list[SellOrder], list[tuple[SellOrder, int]]]:
        """체결된 것으로 추정되는 매도 주문을 목표가 오름차순(퀵타겟이 낮은
        가격이라 먼저 체결)으로 sold_qty만큼 차감해 제거/축소한다.

        Returns:
            (remaining_orders, filled) — remaining_orders는 갱신된 매도 주문
            목록(완전 체결된 건은 제거, 일부 체결된 건은 수량 축소), filled는
            (원본 주문, 체결로 간주한 수량) 목록으로 평균 체결가 계산에 쓰인다.
        """
        ordered = sorted(sell_orders, key=lambda o: o.price)
        remaining: list[SellOrder] = []
        filled: list[tuple[SellOrder, int]] = []
        left = sold_qty
        for so in ordered:
            if left <= 0:
                remaining.append(so)
                continue
            if so.quantity <= left:
                filled.append((so, so.quantity))
                left -= so.quantity
            else:
                filled.append((so, left))
                remaining.append(replace(so, quantity=so.quantity - left))
                left = 0
        return remaining, filled

    # ------------------------------------------------------------------
    # 청산 실행 (3단계 안전 청산)
    # ------------------------------------------------------------------

    async def _execute_exit(self, position: Position, decision: ExitDecision, current_price: int) -> None:
        # 1. 기존 매도 주문(익절 대기) 전량 취소 — 이미 체결된 건은 경고만 하고 넘어간다.
        await self._cancel_sell_orders(position)

        # 2. 실제 보유수량을 확인해 공매도를 방지한다.
        try:
            actual_qty = await self._get_actual_qty(position.stock_code)
        except orders.OrderError:
            logger.error("잔고 조회 실패로 청산 매도를 보류합니다: stock_code=%s", position.stock_code, exc_info=True)
            return

        if actual_qty <= 0:
            logger.info(
                "이미 보유수량이 없어 청산 매도를 생략하고 포지션만 제거합니다: stock_code=%s",
                position.stock_code,
            )
            position_store.remove(position.stock_code)
            return

        # 3. 실제 보유수량으로 시장가 매도.
        try:
            order_no = await asyncio.to_thread(
                orders.place_sell_order, position.stock_code, actual_qty, "3", None, position.exchange
            )
        except orders.OrderError:
            logger.error("청산 매도 주문 실패: stock_code=%s", position.stock_code, exc_info=True)
            return

        position_store.remove(position.stock_code)

        pnl_amount = (current_price - position.entry_price) * actual_qty
        pnl_pct = (current_price - position.entry_price) / position.entry_price * 100
        logger.info(
            "청산 완료: stock_code=%s reason=%s qty=%d price=%d 손익=%d(%.2f%%) order_no=%s",
            position.stock_code,
            decision.reason.value,
            actual_qty,
            current_price,
            pnl_amount,
            pnl_pct,
            order_no,
        )
        exit_decision = replace(
            decision, position=replace(position, quantity=actual_qty), exit_price=current_price
        )
        await asyncio.to_thread(notifier.notify_exit, exit_decision, order_no)
        self._executor.submit(
            trading_db.save_exit,
            position.trade_id,
            current_price,
            decision.reason.value,
            pnl_amount,
            pnl_pct,
        )

    async def _get_actual_qty(self, stock_code: str) -> int:
        holdings = await asyncio.to_thread(orders.get_balance)
        for h in holdings:
            if h.stock_code == stock_code:
                return h.quantity
        return 0

    async def _force_close_all(self) -> None:
        await self._sync_with_account()
        positions = position_store.load()
        if not positions:
            return

        logger.info("장 마감 임박(15:20), 잔여 포지션 전량 강제 청산: %d건", len(positions))
        for position in positions:
            quote_data = await asyncio.to_thread(quote.get_quote, position.stock_code)
            current_price = (
                quote_data.current_price
                if quote_data is not None and quote_data.current_price is not None
                else position.high_water_mark
            )
            decision = ExitDecision(
                reason=ExitReason.TIME_LIMIT,
                message="장 마감 임박 강제 청산",
                position=position,
                exit_price=current_price,
            )
            await self._execute_exit(position, decision, current_price)
            self._exit_count += 1

    # ------------------------------------------------------------------
    # 생명주기: run() -> _async_run()(세션 재시작 백오프) -> _run_session()
    # ------------------------------------------------------------------

    def _install_signal_handlers(self) -> None:
        def handler(signum, _frame) -> None:
            logger.info("종료 신호 수신: %s", signum)
            self._stop.set()

        os_signal.signal(os_signal.SIGINT, handler)
        os_signal.signal(os_signal.SIGTERM, handler)

    async def run(self) -> None:
        self._install_signal_handlers()
        await asyncio.to_thread(notifier.notify_startup)
        try:
            await self._async_run()
        finally:
            await self._shutdown()

    async def _async_run(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            delay = _BACKOFF_SCHEDULE_SEC[min(attempt, len(_BACKOFF_SCHEDULE_SEC) - 1)]
            if delay:
                logger.info("%d초 후 세션을 (재)시작합니다 (연속 실패 %d회)", delay, attempt)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
                break  # 대기 중 정지 신호가 왔으면 바로 종료
            except asyncio.TimeoutError:
                pass

            session_start = time.monotonic()
            try:
                await self._run_session()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.error("세션 실행 중 예외 발생, 재시작합니다", exc_info=True)
                attempt += 1
            else:
                logger.info("세션이 종료 신호로 정상 종료되었습니다")

            if time.monotonic() - session_start >= _STABLE_SESSION_SEC:
                attempt = 0

    async def _run_session(self) -> None:
        """조건검색 WebSocket 루프 + 포지션 가드 루프 + 헬스체크 루프를
        동시에 실행한다. 셋 중 하나가 예외로 죽으면 나머지도 취소하고
        예외를 그대로 올려 _async_run()이 세션 전체를 재시작하게 한다."""
        tasks = [
            asyncio.create_task(self._condition_ws_loop(), name="condition_ws_loop"),
            asyncio.create_task(self._guard_loop(), name="guard_loop"),
            asyncio.create_task(self._health_loop(), name="health_loop"),
        ]
        stop_task = asyncio.create_task(self._stop.wait(), name="stop_wait")
        try:
            done, _pending = await asyncio.wait(
                [*tasks, stop_task], return_when=asyncio.FIRST_COMPLETED
            )
            for t in done:
                if t is not stop_task and not t.cancelled() and t.exception() is not None:
                    raise t.exception()
        finally:
            for t in tasks:
                t.cancel()
            stop_task.cancel()
            await asyncio.gather(*tasks, stop_task, return_exceptions=True)

    async def _condition_ws_loop(self) -> None:
        if not config.CONDITION_IDS:
            logger.error("CONDITION_IDS가 비어 있어 조건검색 WebSocket을 시작할 수 없습니다")
            await self._stop.wait()
            return

        self._condition_subscriptions = [
            (
                KiwoomConditionClient(
                    on_entry=self._handle_ws_entry, notify_error=self._notify_error_async
                ),
                seq,
            )
            for seq in config.CONDITION_IDS
        ]
        await asyncio.gather(
            *(client.run_forever(seq) for client, seq in self._condition_subscriptions)
        )

    async def _notify_error_async(self, message: str) -> None:
        await asyncio.to_thread(notifier.notify_error, message)

    async def _shutdown(self) -> None:
        logger.info("종료 절차를 시작합니다")

        for client, seq in self._condition_subscriptions:
            try:
                await client.close(seq=seq)
            except Exception:
                logger.warning("조건검색 WebSocket 종료 중 오류", exc_info=True)

        trading_db.build_daily_summary(date.today())
        trading_db.refresh_condition_performance()

        await asyncio.to_thread(notifier.notify_shutdown)

        self._executor.shutdown(wait=True)
        logger.info("종료 완료")


def _signal_time_now(raw_hhmmss: str | None) -> str:
    """조건검색 실시간 이벤트의 필드 20(체결시간, HHMMSS)을 오늘 날짜
    (Asia/Seoul) 기준 ISO datetime 문자열로 변환한다."""
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    if raw_hhmmss and len(raw_hhmmss) == 6 and raw_hhmmss.isdigit():
        try:
            now = now.replace(
                hour=int(raw_hhmmss[0:2]),
                minute=int(raw_hhmmss[2:4]),
                second=int(raw_hhmmss[4:6]),
                microsecond=0,
            )
        except ValueError:
            pass
    return now.isoformat()


async def main() -> None:
    config.validate()
    system = QuantTradingSystem()
    await system.run()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    asyncio.run(main())
