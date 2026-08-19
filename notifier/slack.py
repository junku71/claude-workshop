"""Slack 알림 전송 모듈.

SlackNotifier가 #stock-condition(매매 관련)과 #stock-health(시스템 상태) 두
채널에 Block Kit 메시지를 보낸다. slack-sdk 미설치, SLACK_BOT_TOKEN 미설정,
전송 실패 등 어떤 상황에서도 예외를 올리지 않고 logging으로 폴백한다 —
알림 실패가 매매 루프를 막아서는 안 되기 때문이다. slack_sdk.WebClient는
동기 클라이언트라 asyncio 이벤트 루프에서는
`asyncio.to_thread(notifier.notify_xxx, ...)`로 감싸 호출한다.
"""

from __future__ import annotations

import logging

import config
from condition.models import Signal
from trading.models import ExitDecision, ExitReason, Position

logger = logging.getLogger(__name__)

try:
    from slack_sdk import WebClient
    from slack_sdk.errors import SlackApiError
except ImportError:  # slack-sdk 미설치 시 logging 폴백만 동작하게 한다.
    WebClient = None  # type: ignore[assignment, misc]
    SlackApiError = Exception  # type: ignore[assignment, misc]

_EXIT_REASON_LABELS = {
    ExitReason.STOP_LOSS: "손절",
    ExitReason.TIME_LIMIT: "시간 제한",
    ExitReason.TRAILING_STOP: "트레일링 스탑",
    ExitReason.TARGET: "목표가 도달",
}


class SlackNotifier:
    def __init__(self) -> None:
        self._client = (
            WebClient(token=config.SLACK_BOT_TOKEN)
            if WebClient is not None and config.SLACK_BOT_TOKEN
            else None
        )

    # ------------------------------------------------------------------
    # 내부 헬퍼
    # ------------------------------------------------------------------

    def _post(self, channel: str, header: str, body: str) -> None:
        """header + section 블록 메시지 한 건을 독립적으로 전송한다(스레드 미사용).

        클라이언트가 없거나(슬랙 미설정) 채널명이 비어 있으면 logging으로
        폴백한다."""
        if self._client is None or not channel:
            logger.info("[Slack:%s] %s\n%s", channel or "?", header, body)
            return

        blocks = [
            {"type": "header", "text": {"type": "plain_text", "text": header, "emoji": True}},
            {"type": "section", "text": {"type": "mrkdwn", "text": body}},
        ]
        try:
            self._client.chat_postMessage(channel=channel, text=header, blocks=blocks)
        except SlackApiError:
            logger.warning("Slack 메시지 전송 실패: channel=%s", channel, exc_info=True)
        except Exception:
            logger.warning("Slack 메시지 전송 중 예외 발생: channel=%s", channel, exc_info=True)

    @staticmethod
    def _table(rows: list[tuple[str, str]]) -> str:
        """(라벨, 값) 목록을 라벨 폭에 맞춰 정렬한 코드 블록 테이블로 만든다."""
        if not rows:
            return "```\n(없음)\n```"
        label_width = max(len(label) for label, _ in rows)
        lines = [f"{label.ljust(label_width)}  {value}" for label, value in rows]
        return "```\n" + "\n".join(lines) + "\n```"

    # ------------------------------------------------------------------
    # #stock-condition: 매매 관련 알림
    # ------------------------------------------------------------------

    def notify_signal(self, signal: Signal) -> None:
        table = self._table(
            [
                ("종목", f"{signal.stock_name or '(미확인)'}({signal.stock_code})"),
                ("조건식", signal.condition_name),
                (
                    "가격",
                    f"{signal.signal_price:,}원" if signal.signal_price is not None else "(미확인)",
                ),
                (
                    "등락률",
                    f"{signal.signal_change_pct:+.2f}%"
                    if signal.signal_change_pct is not None
                    else "(미확인)",
                ),
                ("거래량", f"{signal.volume:,}" if signal.volume is not None else "(미확인)"),
                ("편입시각", signal.signal_time),
            ]
        )
        self._post(config.SLACK_CHANNEL_CONDITION, "🔔 조건검색 편입 신호", table)

    def notify_entry(self, position: Position, ai_summary: str) -> None:
        strategy = position.strategy
        target_price = round(position.entry_price * (1 + strategy.target_pct / 100))
        stop_price = round(position.entry_price * (1 + strategy.stop_pct / 100))

        table = self._table(
            [
                ("종목", f"{position.stock_name}({position.stock_code})"),
                ("매입가", f"{position.entry_price:,}원"),
                ("수량", f"{position.quantity}주"),
                ("목표가", f"{target_price:,}원 ({strategy.target_pct:+.2f}%)"),
                ("손절가", f"{stop_price:,}원 ({strategy.stop_pct:+.2f}%)"),
                ("전략", position.condition_name),
                ("주문번호", position.order_no),
            ]
        )
        sell_lines = "\n".join(
            f"- {so.quantity}주 @ {so.price:,}원 (주문번호 {so.order_no})"
            for so in position.sell_orders
        ) or "(매도예약 없음)"
        body = f"{table}\n\n*매도 예약*\n{sell_lines}\n\n*AI 판단 요약*\n{ai_summary}"
        self._post(config.SLACK_CHANNEL_CONDITION, "✅ 매수 체결", body)

    def notify_skip(self, signal: Signal, reason: str) -> None:
        table = self._table(
            [
                ("종목", f"{signal.stock_name or '(미확인)'}({signal.stock_code})"),
                ("조건식", signal.condition_name),
                ("편입시각", signal.signal_time),
            ]
        )
        body = f"{table}\n\n*패스 사유*\n{reason}"
        self._post(config.SLACK_CHANNEL_CONDITION, "⏭️ 매수 패스", body)

    def notify_exit(self, decision: ExitDecision, order_no: str) -> None:
        position = decision.position
        pnl_amount = (decision.exit_price - position.entry_price) * position.quantity
        pnl_pct = (decision.exit_price - position.entry_price) / position.entry_price * 100
        reason_label = _EXIT_REASON_LABELS.get(decision.reason, decision.reason.value)

        table = self._table(
            [
                ("종목", f"{position.stock_name}({position.stock_code})"),
                ("사유", reason_label),
                ("매입가", f"{position.entry_price:,}원"),
                ("청산가", f"{decision.exit_price:,}원"),
                ("수익률", f"{pnl_pct:+.2f}%"),
                ("손익금액", f"{pnl_amount:+,}원"),
                ("주문번호", order_no),
            ]
        )
        body = f"{table}\n\n{decision.message}"
        self._post(config.SLACK_CHANNEL_CONDITION, "🔚 청산", body)

    # ------------------------------------------------------------------
    # #stock-health: 시스템 상태 알림
    # ------------------------------------------------------------------

    def notify_startup(self) -> None:
        table = self._table(
            [
                ("모드", "모의투자" if config.USE_MOCK else "실전투자"),
                ("Entry 모델", config.ENTRY_MODEL),
                ("매수 시간", f"~{config.SKIP_AFTER_HOUR}시"),
                ("Guard 주기", f"{config.GUARD_INTERVAL_SEC}초"),
            ]
        )
        self._post(config.SLACK_CHANNEL_HEALTH, "🚀 매매 시스템 시작", table)

    def notify_shutdown(self) -> None:
        self._post(config.SLACK_CHANNEL_HEALTH, "🛑 매매 시스템 종료", "시스템이 정상적으로 종료되었습니다.")

    def notify_error(self, msg: str) -> None:
        self._post(config.SLACK_CHANNEL_HEALTH, "⚠️ 오류 발생", msg)

    def notify_health(self, entries: int, exits: int, positions: int) -> None:
        """Slack으로는 보내지 않고 로그만 남긴다 — 헬스체크는 10분 간격으로
        너무 잦아 채널 소음이 되기 쉽다."""
        logger.info("헬스체크: 신호/진입=%d건 청산=%d건 보유=%d종목", entries, exits, positions)


notifier = SlackNotifier()
