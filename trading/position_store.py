"""포지션을 .positions.json 파일에 영구 저장하는 모듈.

프로그램이 재시작되어도 QuantTradingSystem이 보유 포지션 정보를 잃지 않도록
Position 목록을 디스크에 JSON으로 직렬화/역직렬화한다.
"""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from trading.models import Position, SellOrder, Strategy

DEFAULT_PATH = Path(__file__).resolve().parent.parent / ".positions.json"


def _to_dict(position: Position) -> dict:
    data = asdict(position)
    data["entry_time"] = position.entry_time.isoformat()
    data["tranche2_deadline"] = (
        position.tranche2_deadline.isoformat() if position.tranche2_deadline else None
    )
    return data


def _from_dict(data: dict) -> Position:
    data = dict(data)
    data["entry_time"] = datetime.fromisoformat(data["entry_time"])
    deadline = data.get("tranche2_deadline")
    data["tranche2_deadline"] = datetime.fromisoformat(deadline) if deadline else None
    strategy = Strategy(**data.pop("strategy"))
    sell_orders = tuple(SellOrder(**o) for o in data.pop("sell_orders", []))
    return Position(strategy=strategy, sell_orders=sell_orders, **data)


def load(path: Path = DEFAULT_PATH) -> list[Position]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    return [_from_dict(item) for item in raw]


def save(positions: list[Position], path: Path = DEFAULT_PATH) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump([_to_dict(p) for p in positions], f, ensure_ascii=False, indent=2)


def add(position: Position, path: Path = DEFAULT_PATH) -> None:
    positions = load(path)
    positions.append(position)
    save(positions, path)


def remove(stock_code: str, path: Path = DEFAULT_PATH) -> None:
    positions = [p for p in load(path) if p.stock_code != stock_code]
    save(positions, path)


def update_high_water_mark(
    stock_code: str, new_high: int, path: Path = DEFAULT_PATH
) -> None:
    positions = load(path)
    updated = [
        replace(p, high_water_mark=new_high) if p.stock_code == stock_code else p
        for p in positions
    ]
    save(updated, path)
