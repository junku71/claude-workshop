"""condition 모듈에서 사용하는 불변 데이터 모델."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Signal:
    """조건검색 편입 이벤트 하나를 나타내는 불변 값 객체.

    stock_name/signal_price/signal_change_pct/volume은 Optional이다. 키움
    조건검색 실시간(ka10173) 이벤트는 종목코드/편입탈퇴구분/시간만 담고
    있어(문서 기준), 이 필드들은 별도 시세조회로 채우기 전까지 None일 수
    있다.
    """

    stock_code: str
    stock_name: str | None
    condition_name: str
    signal_price: int | None
    signal_change_pct: float | None
    volume: int | None
    signal_time: str
