"""조건검색 편입 신호에 대해 실제 매수 여부를 판단하는 AI 진입 에이전트.

.claude/agents/quant-trader.md에 정의된 quant-trader 서브에이전트를 Claude
Code CLI subprocess로 호출한다. 비동기 함수이므로 QuantTradingSystem
오케스트레이터의 이벤트 루프에서 바로 await할 수 있다.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime

import config
from condition.models import Signal

logger = logging.getLogger(__name__)

AGENT_NAME = "quant-trader"

# kiwoom MCP 서버(999.project/kiwoom_mcp/server.py)에 등록된 15개 도구 중
# place_sell_order만 제외한 화이트리스트. 청산(매도)은 Position Guard가
# 코드 기반으로 전담하므로(CLAUDE.md), 진입 에이전트에게는 매도 실행 권한을
# 주지 않는다.
ALLOWED_MCP_TOOLS = [
    # 조회 도구
    "mcp__kiwoom__get_stock_info",
    "mcp__kiwoom__get_daily_chart",
    "mcp__kiwoom__get_minute_chart",
    "mcp__kiwoom__get_balance",
    "mcp__kiwoom__get_deposit",
    "mcp__kiwoom__get_open_orders",
    "mcp__kiwoom__list_conditions",
    "mcp__kiwoom__search_by_condition",
    "mcp__kiwoom__subscribe_condition_realtime",
    "mcp__kiwoom__kiwoom_search",
    "mcp__kiwoom__kiwoom_api",
    # 주문 관리 도구 (기존 주문 취소/정정 확인용, 신규 매도는 불가)
    "mcp__kiwoom__cancel_order",
    "mcp__kiwoom__modify_order",
    # 주문 실행 도구
    "mcp__kiwoom__place_buy_order",
]

# 매수 주문 시 사용할 거래소 구분. kiwoom_mcp의 dmst_stex_tp 기본값과 동일.
_DEFAULT_EXCHANGE = "KRX"

# 동시에 실행되는 진입 에이전트 subprocess를 최대 2개로 제한한다.
# 키움 REST API 초당 호출 제한과 Claude Code CLI 리소스 사용량을 고려한 값.
_semaphore = asyncio.Semaphore(2)

# 조건식 이름 -> 검증 가이드. quant-trader.md "조건별 검증 가이드" 절과 동일한
# 내용을 관리한다. STRATEGY_MAP에 조건식이 새로 등록될 때마다 이어서
# 추가해야 하며, quant-trader.md 쪽 문서도 함께 갱신한다.
_VERIFICATION_GUIDES: dict[str, str] = {
    "장중스윙_외국인기관동반매수": """이 조건식은 전일(1봉전) 기준 외국인과 기관이 각각 순매수했던 시가총액
3000억 이상 종목을, 오늘 09:00~10:00 장 초반에 포착해 진입한다. "어제
수급이 좋았던 종목이 오늘 아침에도 그 흐름을 이어가는지"를 노리는
전략이므로, 아래 포인트를 실시간 데이터로 반드시 재검증한다.

① 오늘 진짜 매수세가 이어지고 있는가 — 호가창(kiwoom_api, ka10004)에서
   매수잔량이 매도잔량보다 우위인지, 매도벽이 얇아지고 있는지 확인한다.
   어제 수급이 좋았어도 오늘 아침 차익실현 매물이 쏟아지는 중이면 패스한다.
② 어제 수급이 일회성 이벤트가 아니라 실제 추세로 이어지는가 — 분봉
   차트로 최근 상승 흐름이 이어지는지, 이미 시가에서 고점을 찍고 꺾이는
   중인지 확인한다.
③ 시가총액 필터를 통과해도 오늘 실제 유동성이 받쳐주는가 — 거래대금이
   충분한지 확인한다. 유동성이 얕으면 트레일링 스탑 발동 시 슬리피지
   위험이 있다.
④ 이미 추격매수 구간은 아닌가 — 당일 시가·저가 대비 이미 과도하게 오른
   상태라면 트레일링형이라도 초기 진입가가 나쁘면 목표/손절 구조가
   깨진다. 추격매수 금지 규칙을 반드시 적용한다.""",
}

_DEFAULT_VERIFICATION_GUIDE = (
    "STRATEGY_MAP에 등록되지 않은 조건식이다. 기본 추세, 거래량, 호가창을 "
    "종합적으로 검증해 신중하게 판단한다."
)


class EntryParseError(RuntimeError):
    pass


@dataclass(frozen=True)
class Position:
    """진입에 성공한 종목 하나를 나타내는 불변 값 객체.

    Position Guard(청산 판단)가 high_water_mark를 기준으로 트레일링 스탑을
    계산하므로, 진입 시점에는 entry_price와 동일하게 초기화한다.
    """

    stock_code: str
    stock_name: str | None
    entry_price: int
    quantity: int
    entry_time: datetime
    condition_name: str
    strategy: config.StrategyParams
    exchange: str
    order_no: str
    high_water_mark: int


async def call_entry_agent(
    signal: Signal, strategy: config.StrategyParams
) -> tuple[bool, Position | None, str]:
    """조건검색 편입 신호에 대해 quant-trader 에이전트로 매수 여부를 판단한다.

    CLI 타임아웃, 비정상 종료, 파싱 실패 등 어떤 에러가 나도 예외를 던지지
    않고 (False, None, 사유)로 패스 처리한다 — 진입 판단 실패가 오케스트레이터
    전체를 멈추게 해서는 안 된다.
    """
    prompt = _build_entry_prompt(signal, strategy)
    allowed = ",".join(ALLOWED_MCP_TOOLS)
    cmd = [
        config.CLAUDE_BIN,
        "--print",
        f"--model={config.ENTRY_MODEL}",
        "--agent=quant-trader",
        f"--allowedTools={allowed}",
        "-p",
        prompt,
    ]

    async with _semaphore:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError:
            logger.exception(
                "%s 에이전트 subprocess 실행 실패: stock_code=%s",
                AGENT_NAME,
                signal.stock_code,
            )
            return False, None, "에이전트 실행 실패로 패스 처리"

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=config.ENTRY_AGENT_TIMEOUT_SEC
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            logger.warning(
                "%s 에이전트 타임아웃(%.0f초) 초과, 패스 처리: stock_code=%s",
                AGENT_NAME,
                config.ENTRY_AGENT_TIMEOUT_SEC,
                signal.stock_code,
            )
            return False, None, f"{config.ENTRY_AGENT_TIMEOUT_SEC:.0f}초 타임아웃으로 패스 처리"

    stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
    if stderr_text:
        logger.info("%s stderr: %s", AGENT_NAME, stderr_text)

    if proc.returncode != 0:
        logger.warning(
            "%s 에이전트 비정상 종료(exit=%s), 패스 처리: stock_code=%s",
            AGENT_NAME,
            proc.returncode,
            signal.stock_code,
        )
        return False, None, f"에이전트 exit={proc.returncode}로 패스 처리"

    stdout_text = stdout_bytes.decode("utf-8", errors="replace").strip()

    try:
        return _parse_entry_result(stdout_text, signal, strategy)
    except EntryParseError:
        logger.error(
            "%s 결과 파싱 실패, 패스 처리: stock_code=%s output=%s",
            AGENT_NAME,
            signal.stock_code,
            stdout_text[:500],
            exc_info=True,
        )
        return False, None, "결과 파싱 실패로 패스 처리"


def _build_entry_prompt(signal: Signal, strategy: config.StrategyParams) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if config.SPLIT_TRADE_ENABLED:
        tranche1_amount = int(config.TRADE_AMOUNT * config.TRANCHE1_BUY_RATIO)
    else:
        tranche1_amount = config.TRADE_AMOUNT

    guide = _VERIFICATION_GUIDES.get(signal.condition_name, _DEFAULT_VERIFICATION_GUIDE)

    trailing_line = ""
    if strategy.style == "trailing":
        trailing_line = (
            f"- 트레일링 활성화: +{strategy.trailing_activate_pct}%, "
            f"트레일링 하락폭: {strategy.trailing_drop_pct}%\n"
        )

    return f"""## 현재 시각
{now}

## 조건검색 편입 신호
- 종목코드: {signal.stock_code}
- 종목명: {signal.stock_name or "(미확인, get_stock_info로 조회 필요)"}
- 조건식: {signal.condition_name}
- 편입 시각: {signal.signal_time}
- 편입 시점 가격: {signal.signal_price if signal.signal_price is not None else "(미확인)"}
- 편입 시점 등락률: {signal.signal_change_pct if signal.signal_change_pct is not None else "(미확인)"}%
- 편입 시점 거래량: {signal.volume if signal.volume is not None else "(미확인)"}

## 전략 파라미터 (STRATEGY_MAP 기준)
- 스타일: {strategy.style}
- 목표 수익률: {strategy.target_pct}%
- 손절률: {strategy.stop_pct}%
- 최대 보유 시간: {strategy.max_hold_min}분
- 매수 마감 시각: {strategy.skip_after_hour}시 이후 신규 진입 금지
{trailing_line}
## 1차 매수 예산
이번 신호에 대한 1차(tranche1) 매수 금액은 {tranche1_amount:,}원이다.
매수 결정 시 이 예산 내에서 매수 가능한 수량을 계산해 place_buy_order를
호출한다.

## 이 조건식의 검증 가이드
{guide}

## 진행 순서
1. 조회: get_stock_info로 기본 정보(현재가, 시가총액 등)를 확인하고,
   get_minute_chart로 최근 분봉 추세를, kiwoom_api(ka10004)로 호가창을
   조회한다. 위 검증 가이드에서 요구하는 항목을 빠짐없이 확인한다.
2. 분석: 조회한 데이터를 검증 가이드 및 추가 제약(추격매수 금지, 보유
   종목 수 제한, 장 시간 외 매수 금지)에 비추어 분석한다.
3. 판단: 확신이 서지 않으면 무조건 패스한다.
4. 주문: 매수로 판단했다면 get_balance로 보유 종목 수와 예수금을 다시
   확인한 뒤, 1차 매수 예산 내에서 place_buy_order를 호출한다.

반드시 quant-trader.md에 정의된 출력 형식(매수 시 [결정]/[종목]/[이유]/
[주문]/[매입가], 패스 시 [결정]/[종목]/[이유])으로만 답한다."""


def _parse_entry_result(
    stdout_text: str, signal: Signal, strategy: config.StrategyParams
) -> tuple[bool, Position | None, str]:
    decision_match = re.search(r"\[결정\]\s*(매수|패스)", stdout_text)
    if not decision_match:
        raise EntryParseError(f"[결정] 태그를 찾을 수 없습니다: {stdout_text[:500]}")

    if decision_match.group(1) == "패스":
        return False, None, stdout_text

    order_match = re.search(r"\[주문\]\s*수량\s*=\s*(\d+)\s*주\s*주문번호\s*=\s*(\S+)", stdout_text)
    if not order_match:
        raise EntryParseError(f"[주문] 태그를 찾을 수 없습니다: {stdout_text[:500]}")

    price_match = re.search(r"\[매입가\]\s*(\d+)", stdout_text)
    if not price_match:
        raise EntryParseError(f"[매입가] 태그를 찾을 수 없습니다: {stdout_text[:500]}")

    quantity = int(order_match.group(1))
    order_no = order_match.group(2)
    entry_price = int(price_match.group(1))

    position = Position(
        stock_code=signal.stock_code,
        stock_name=signal.stock_name,
        entry_price=entry_price,
        quantity=quantity,
        entry_time=datetime.now(),
        condition_name=signal.condition_name,
        strategy=strategy,
        exchange=_DEFAULT_EXCHANGE,
        order_no=order_no,
        high_water_mark=entry_price,
    )
    return True, position, stdout_text
