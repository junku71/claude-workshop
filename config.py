"""환경변수 기반 설정 모듈.

다른 모듈에서는 `import config` 후 `config.APP_KEY`, `config.TRADE_AMOUNT`
처럼 모듈 수준 상수로 직접 접근한다.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _get_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() == "true"


def _get_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _get_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


# --- Kiwoom REST API ---
APP_KEY = os.getenv("KIWOOM_APP_KEY", "")
SECRET_KEY = os.getenv("KIWOOM_SECRET_KEY", "")
ACCOUNT_NO = os.getenv("KIWOOM_ACCOUNT_NO", "")
USE_MOCK = _get_bool("KIWOOM_USE_MOCK", True)
BASE_URL = "https://mockapi.kiwoom.com" if USE_MOCK else "https://api.kiwoom.com"

# --- Claude Code CLI / AI 모델 ---
ENTRY_MODEL = os.getenv("ENTRY_MODEL", "claude-sonnet-5")
ENTRY_AGENT_TIMEOUT_SEC = _get_float("ENTRY_AGENT_TIMEOUT_SEC", 180.0)
CLAUDE_BIN = os.getenv("CLAUDE_BIN", "claude")

# --- Slack 알림 ---
SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN", "")
SLACK_CHANNEL_CONDITION = os.getenv("SLACK_CHANNEL_CONDITION", "")
SLACK_CHANNEL_HEALTH = os.getenv("SLACK_CHANNEL_HEALTH", "")

# --- 매매 설정 ---
TRADE_AMOUNT = _get_int("TRADE_AMOUNT", 500_000)
MAX_POSITIONS = _get_int("MAX_POSITIONS", 3)
MAX_DAILY_LOSS = _get_int("MAX_DAILY_LOSS", 300_000)

# --- 포지션 가드 ---
GUARD_INTERVAL_SEC = _get_int("GUARD_INTERVAL_SEC", 5)

# --- 분할매수/매도 ---
SPLIT_TRADE_ENABLED = _get_bool("SPLIT_TRADE_ENABLED", True)
TRANCHE1_BUY_RATIO = _get_float("TRANCHE1_BUY_RATIO", 0.6)
TRANCHE2_PULLBACK_PCT = _get_float("TRANCHE2_PULLBACK_PCT", -0.5)
TRANCHE2_MOMENTUM_PCT = _get_float("TRANCHE2_MOMENTUM_PCT", 0.3)
TRANCHE2_TIMEOUT_SEC = _get_int("TRANCHE2_TIMEOUT_SEC", 180)
QUICK_TARGET_PCT = _get_float("QUICK_TARGET_PCT", 1.5)
QUICK_TARGET_SELL_RATIO = _get_float("QUICK_TARGET_SELL_RATIO", 0.4)

# --- 진입/청산 파라미터 (기본 전략) ---
TARGET_PCT = _get_float("TARGET_PCT", 2.5)
STOP_LOSS_PCT = _get_float("STOP_LOSS_PCT", -1.5)
MAX_HOLD_MINUTES = _get_int("MAX_HOLD_MINUTES", 15)
MIN_CONFIDENCE = _get_float("MIN_CONFIDENCE", 0.70)
CHASE_BUY_LIMIT_PCT = _get_float("CHASE_BUY_LIMIT_PCT", 1.0)
SKIP_BEFORE_MIN = _get_int("SKIP_BEFORE_MIN", 5)
SKIP_AFTER_HOUR = _get_int("SKIP_AFTER_HOUR", 14)

# --- 트레일링 스탑 ---
TRAILING_ACTIVATE_PCT = _get_float("TRAILING_ACTIVATE_PCT", 1.0)
TRAILING_DROP_PCT = _get_float("TRAILING_DROP_PCT", 0.7)

# --- 조건식 모니터링 ---
CONDITION_IDS = [c for c in os.getenv("CONDITION_IDS", "").split(",") if c]

# --- Database ---
DB_ENABLED = _get_bool("DB_ENABLED", False)
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")  # Python 미사용, Next.js 대시보드(Part 10)가 참조


@dataclass(frozen=True)
class StrategyParams:
    target_pct: float
    stop_pct: float
    max_hold_min: int
    skip_after_hour: int
    style: str = "default"
    trailing_activate_pct: float | None = None
    trailing_drop_pct: float | None = None


_DEFAULT_STRATEGY = StrategyParams(
    target_pct=TARGET_PCT,
    stop_pct=STOP_LOSS_PCT,
    max_hold_min=MAX_HOLD_MINUTES,
    skip_after_hour=SKIP_AFTER_HOUR,
)

# 조건식 이름 -> 전략 파라미터. Part 05에서 조건식을 만들 때마다 항목을 추가한다.
STRATEGY_MAP: dict[str, StrategyParams] = {
    # "거래량급증": StrategyParams(
    #     target_pct=3.0, stop_pct=-1.5, max_hold_min=20, skip_after_hour=14, style="momentum",
    # ),
    "장중스윙_외국인기관동반매수": StrategyParams(
        target_pct=5.0,
        stop_pct=-2.5,
        max_hold_min=300,
        skip_after_hour=14,
        style="trailing",
        trailing_activate_pct=1.5,
        trailing_drop_pct=1.0,
    ),
}


def get_condition_strategy(condition_name: str) -> StrategyParams:
    return STRATEGY_MAP.get(condition_name, _DEFAULT_STRATEGY)


def validate() -> None:
    if not APP_KEY:
        raise ValueError("KIWOOM_APP_KEY가 설정되지 않았습니다.")
    if not SECRET_KEY:
        raise ValueError("KIWOOM_SECRET_KEY가 설정되지 않았습니다.")
    if not (shutil.which(CLAUDE_BIN) or os.path.isfile(CLAUDE_BIN)):
        raise ValueError(f"CLAUDE_BIN 경로를 찾을 수 없습니다: {CLAUDE_BIN}")
