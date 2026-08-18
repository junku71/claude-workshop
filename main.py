"""키움증권 AI 매매 시스템 엔트리포인트."""

from __future__ import annotations

import asyncio

import config


async def main() -> None:
    config.validate()
    # TODO: QuantTradingSystem 오케스트레이터 기동


if __name__ == "__main__":
    asyncio.run(main())
