"""키움증권 OAuth2 토큰 관리 모듈.

키움은 앱키(appkey)당 유효한 토큰이 1개뿐이며, 새 토큰을 발급받으면 기존
토큰이 즉시 무효화된다. 이 프로세스뿐 아니라 kiwoom_mcp·백엔드·웹도 같은
앱키를 쓰므로, 서로 모르게 재발급을 반복하면 계속 서로의 토큰을 무효화하게
된다. 이를 막기 위해 Supabase의 kiwoom_token 테이블(env='mock'|'real')을
프로세스·호스트 간 공유 캐시로 사용한다. 로컬 파일이나 락은 쓰지 않는다.

캐시는 2단계 + best-effort로 동작한다:
1. 메모리 캐시(_cache) — 같은 프로세스 내에서는 이것만으로 충분히 빠르다.
2. Supabase 공유 캐시 — 다른 프로세스/호스트가 이미 발급한 토큰이 있으면
   그걸 재사용한다. SUPABASE_URL/KEY가 없거나 호출이 실패해도 토큰 발급
   자체는 항상 진행되어야 하므로, Supabase 관련 실패는 전부 비치명적으로
   처리하고 로그만 남긴다.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

import config

logger = logging.getLogger(__name__)

ENV = "mock" if config.USE_MOCK else "real"

# 만료 60초 전부터는 곧 무효화될 토큰으로 간주하고 갱신 대상으로 취급한다.
_EXPIRY_MARGIN_SEC = 60

_http = httpx.Client(timeout=10.0)

_cache: dict[str, Any] = {"token": None, "expires_at": None}


def get_token() -> str:
    """유효한 토큰을 반환한다. 메모리 → Supabase → 신규발급 순으로 확인한다."""
    if _is_valid(_cache["expires_at"]):
        return _cache["token"]

    row = _read_supabase_cache(ENV)
    if row and _is_valid(row.get("expires_at")):
        _cache["token"] = row["access_token"]
        _cache["expires_at"] = row["expires_at"]
        return row["access_token"]

    return _issue_and_store()


def force_refresh() -> str:
    """메모리·Supabase 캐시를 모두 비우고 강제로 새 토큰을 발급한다."""
    _cache["token"] = None
    _cache["expires_at"] = None
    _clear_supabase_cache(ENV)
    return _issue_and_store()


def _issue_and_store() -> str:
    """토큰을 새로 발급하되, 그 직전에 Supabase를 한 번 더 확인해 동시 발급
    충돌을 완화한다. 다른 프로세스가 방금 발급했다면 그 토큰을 그대로 쓴다
    (앱키당 토큰 1개 제약 때문에 여기서 또 발급하면 방금 그 토큰이 무효화됨).
    """
    row = _read_supabase_cache(ENV)
    if row and _is_valid(row.get("expires_at")):
        _cache["token"] = row["access_token"]
        _cache["expires_at"] = row["expires_at"]
        return row["access_token"]

    token, expires_at = _issue_token()
    _cache["token"] = token
    _cache["expires_at"] = expires_at
    _write_supabase_cache(ENV, {"access_token": token, "expires_at": expires_at})
    return token


def _is_valid(expires_at: float | None) -> bool:
    return expires_at is not None and time.time() < expires_at - _EXPIRY_MARGIN_SEC


def _supabase_headers() -> dict[str, str]:
    return {
        "apikey": config.SUPABASE_KEY,
        "authorization": f"Bearer {config.SUPABASE_KEY}",
        "Content-Type": "application/json",
    }


def _read_supabase_cache(env: str) -> dict[str, Any] | None:
    if not (config.SUPABASE_URL and config.SUPABASE_KEY):
        return None
    try:
        resp = _http.get(
            f"{config.SUPABASE_URL}/rest/v1/kiwoom_token",
            params={"env": f"eq.{env}", "select": "access_token,expires_at"},
            headers=_supabase_headers(),
            timeout=5.0,
        )
        if resp.status_code != 200:
            logger.warning("Supabase 토큰 캐시 조회 실패: HTTP %s", resp.status_code)
            return None
        rows = resp.json()
        if not rows:
            return None
        row = rows[0]
        return {"access_token": row["access_token"], "expires_at": float(row["expires_at"])}
    except Exception:
        logger.warning("Supabase 토큰 캐시 조회 중 예외 발생", exc_info=True)
        return None


def _write_supabase_cache(env: str, entry: dict[str, Any]) -> None:
    if not (config.SUPABASE_URL and config.SUPABASE_KEY):
        return
    try:
        resp = _http.post(
            f"{config.SUPABASE_URL}/rest/v1/kiwoom_token",
            params={"on_conflict": "env"},
            headers={**_supabase_headers(), "Prefer": "resolution=merge-duplicates"},
            json={"env": env, **entry},
            timeout=5.0,
        )
        if resp.status_code >= 400:
            logger.warning("Supabase 토큰 캐시 저장 실패: HTTP %s %s", resp.status_code, resp.text)
    except Exception:
        logger.warning("Supabase 토큰 캐시 저장 중 예외 발생", exc_info=True)


def _clear_supabase_cache(env: str) -> None:
    if not (config.SUPABASE_URL and config.SUPABASE_KEY):
        return
    try:
        resp = _http.delete(
            f"{config.SUPABASE_URL}/rest/v1/kiwoom_token",
            params={"env": f"eq.{env}"},
            headers=_supabase_headers(),
            timeout=5.0,
        )
        if resp.status_code >= 400:
            logger.warning("Supabase 토큰 캐시 삭제 실패: HTTP %s %s", resp.status_code, resp.text)
    except Exception:
        logger.warning("Supabase 토큰 캐시 삭제 중 예외 발생", exc_info=True)


def _issue_token() -> tuple[str, float]:
    """키움 OAuth2 토큰을 새로 발급한다 (au10001). 실패 시 예외를 그대로
    전파한다 — 발급 자체는 이 시스템의 핵심 경로이므로 비치명적으로 숨기지
    않는다.
    """
    resp = _http.post(
        f"{config.BASE_URL}/oauth2/token",
        json={
            "grant_type": "client_credentials",
            "appkey": config.APP_KEY,
            "secretkey": config.SECRET_KEY,
        },
        headers={"Content-Type": "application/json;charset=UTF-8"},
        timeout=10.0,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("return_code") not in (0, None):
        raise RuntimeError(f"키움 토큰 발급 실패: {data.get('return_msg')}")

    token = data["token"]
    expires_at = _expires_dt_to_epoch(data["expires_dt"])
    return token, expires_at


def _expires_dt_to_epoch(expires_dt: str) -> float:
    dt = datetime.strptime(expires_dt, "%Y%m%d%H%M%S").replace(tzinfo=ZoneInfo("Asia/Seoul"))
    return dt.timestamp()
