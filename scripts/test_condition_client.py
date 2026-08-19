"""condition/client.py 수동 테스트 스크립트.

KiwoomConditionClient를 실제로 연결해 on_entry/on_exit 콜백에서 편입/이탈
신호를 콘솔에 출력한다. 10초간 수신 후 정리하고 종료한다.

사용법:
    uv run python scripts/test_condition_client.py [조건식 seq]

seq를 생략하면 CNSRLST로 조회한 첫 번째 조건식을 구독한다.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

from condition.client import KiwoomConditionClient, save_signal_on_entry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# 기본 10초. 실제 편입 신호를 기다려야 할 때는 TEST_DURATION_SEC 환경변수로 늘릴 수 있다.
DURATION_SEC = float(os.environ.get("TEST_DURATION_SEC", 10.0))


async def on_entry(data: dict) -> None:
    print(f"[편입] {data['stock_code']} {data.get('stock_name') or ''} time={data.get('time')}")
    await save_signal_on_entry(data)


def on_exit(data: dict) -> None:
    print(f"[이탈] {data['stock_code']} {data.get('stock_name') or ''} time={data.get('time')}")


async def main() -> None:
    client = KiwoomConditionClient(on_entry=on_entry, on_exit=on_exit)

    await client.connect()
    await client.login()

    conditions = await client.list_conditions()
    if not conditions:
        print("등록된 조건식이 없습니다.")
        await client.close()
        return
    print(f"조건식 목록: {conditions}")

    seq = sys.argv[1] if len(sys.argv) > 1 else conditions[0][0]
    name = dict(conditions).get(seq, "?")
    print(f"구독할 조건식: seq={seq} name={name}")

    await client.subscribe(seq, condition_name=name)

    print(f"{DURATION_SEC:.0f}초 동안 실시간 편입/이탈 신호를 수신합니다...")
    try:
        await asyncio.wait_for(client.listen(), timeout=DURATION_SEC)
    except asyncio.TimeoutError:
        print("수신 시간 종료.")
    finally:
        await client.close(seq=seq)
        print("연결을 정리하고 종료했습니다.")


if __name__ == "__main__":
    asyncio.run(main())
