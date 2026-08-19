"""Supabase 기반 거래 기록 저장소.

`config.DB_ENABLED=false`면 모든 메서드가 즉시 리턴하는 no-op이 된다.
쓰기 메서드는 전부 ThreadPoolExecutor로 fire-and-forget 실행되며, 실패해도
예외를 매매 로직으로 전파하지 않고 로그만 남긴다. 매매 판단 경로에 있는
`get_open_positions()`만 결과가 즉시 필요하므로 동기로 실행한다.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date as Date
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from supabase import Client, create_client

import config

logger = logging.getLogger(__name__)


class ExitDecision(Protocol):
    """Position Guard가 반환하는 청산 판단이 갖춰야 할 최소 형태."""

    exit_price: int
    exit_reason: str
    pnl_amount: int
    pnl_pct: float


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TradingDB:
    def __init__(self) -> None:
        self.enabled = config.DB_ENABLED
        self._client: Client | None = None
        self._executor: ThreadPoolExecutor | None = None
        if self.enabled:
            self._client = create_client(config.SUPABASE_URL, config.SUPABASE_KEY)
            self._executor = ThreadPoolExecutor(
                max_workers=4, thread_name_prefix="tradingdb"
            )

    def _submit(self, label: str, fn: Any, *args: Any, **kwargs: Any) -> None:
        if not self.enabled:
            return

        def _run() -> None:
            try:
                fn(*args, **kwargs)
            except Exception:
                logger.error("TradingDB.%s 실패", label, exc_info=True)

        self._executor.submit(_run)

    # --- signals ---

    def _register_condition(self, condition_name: str | None) -> None:
        if not condition_name:
            return
        self._client.table("hts_conditions").upsert(
            {"name": condition_name}, on_conflict="name", ignore_duplicates=True
        ).execute()

    def save_signal(self, data: dict[str, Any]) -> None:
        def _do() -> None:
            self._register_condition(data.get("condition_name"))
            self._client.table("signals").insert(data).execute()

        self._submit("save_signal", _do)

    def update_ai_decision(
        self,
        signal_id: str,
        ai_action: str,
        ai_summary: str,
        ai_model: str,
        ai_latency_ms: int,
    ) -> None:
        def _do() -> None:
            self._client.table("signals").update(
                {
                    "ai_action": ai_action,
                    "ai_summary": ai_summary,
                    "ai_model": ai_model,
                    "ai_latency_ms": ai_latency_ms,
                }
            ).eq("id", signal_id).execute()

        self._submit("update_ai_decision", _do)

    # --- trades ---

    def save_trade(self, data: dict[str, Any]) -> None:
        def _do() -> None:
            self._client.table("trades").insert(data).execute()

        self._submit("save_trade", _do)

    def save_sell_orders(self, trade_id: str, orders: list[dict[str, Any]]) -> None:
        def _do() -> None:
            rows = [{**order, "trade_id": trade_id} for order in orders]
            self._client.table("sell_orders").insert(rows).execute()

        self._submit("save_sell_orders", _do)

    def _update_exit(
        self,
        trade_id: str,
        exit_price: int,
        exit_reason: str,
        pnl_amount: int,
        pnl_pct: float,
    ) -> None:
        self._client.table("trades").update(
            {
                "exit_price": exit_price,
                "exit_time": _now_iso(),
                "exit_reason": exit_reason,
                "pnl_amount": pnl_amount,
                "pnl_pct": pnl_pct,
            }
        ).eq("id", trade_id).execute()

    def save_exit(
        self,
        trade_id: str,
        exit_price: int,
        exit_reason: str,
        pnl_amount: int,
        pnl_pct: float,
    ) -> None:
        self._submit(
            "save_exit",
            self._update_exit,
            trade_id,
            exit_price,
            exit_reason,
            pnl_amount,
            pnl_pct,
        )

    def close_trade(self, trade_id: str, decision: ExitDecision) -> None:
        self._submit(
            "close_trade",
            self._update_exit,
            trade_id,
            decision.exit_price,
            decision.exit_reason,
            decision.pnl_amount,
            decision.pnl_pct,
        )

    def close_trade_target(
        self,
        trade_id: str,
        stock_code: str,
        exit_price: int,
        pnl_pct: float,
        pnl_amount: int,
    ) -> None:
        self._submit(
            f"close_trade_target({stock_code})",
            self._update_exit,
            trade_id,
            exit_price,
            "목표가",
            pnl_amount,
            pnl_pct,
        )

    def get_open_positions(self) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        try:
            resp = self._client.table("v_open_positions").select("*").execute()
            return resp.data
        except Exception:
            logger.error("TradingDB.get_open_positions 실패", exc_info=True)
            return []

    # --- daily summary ---

    def save_daily_summary(self, data: dict[str, Any]) -> None:
        def _do() -> None:
            self._client.table("daily_summaries").upsert(
                data, on_conflict="date"
            ).execute()

        self._submit("save_daily_summary", _do)

    def build_daily_summary(self, date: Date | str) -> None:
        def _do() -> None:
            day = date if isinstance(date, Date) else Date.fromisoformat(date)
            start = day.isoformat()
            end = (day + timedelta(days=1)).isoformat()

            signals_resp = (
                self._client.table("signals")
                .select("id", count="exact")
                .gte("signal_time", start)
                .lt("signal_time", end)
                .execute()
            )
            trades_resp = (
                self._client.table("trades")
                .select("pnl_amount, exit_time")
                .gte("entry_time", start)
                .lt("entry_time", end)
                .execute()
            )
            closed = [t for t in trades_resp.data if t.get("exit_time") is not None]
            win_count = sum(1 for t in closed if (t.get("pnl_amount") or 0) > 0)
            loss_count = sum(1 for t in closed if (t.get("pnl_amount") or 0) <= 0)
            total_pnl = sum(t.get("pnl_amount") or 0 for t in closed)

            summary = {
                "date": start,
                "total_signals": signals_resp.count or 0,
                "total_trades": len(trades_resp.data),
                "win_count": win_count,
                "loss_count": loss_count,
                "total_pnl": total_pnl,
            }
            self._client.table("daily_summaries").upsert(
                summary, on_conflict="date"
            ).execute()

        self._submit("build_daily_summary", _do)

    # --- materialized view ---

    def refresh_condition_performance(self) -> None:
        def _do() -> None:
            self._client.rpc("refresh_condition_performance", {}).execute()

        self._submit("refresh_condition_performance", _do)


db = TradingDB()
