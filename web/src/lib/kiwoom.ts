import { sql } from "@/lib/db";

/**
 * 키움증권 REST API 클라이언트 (서버 전용).
 *
 * 키움은 앱키(appkey)당 유효한 토큰이 1개뿐이라 백엔드(main.py)/MCP/웹이
 * 서로 모르게 재발급을 반복하면 서로의 토큰을 무효화한다. Supabase의
 * kiwoom_token 테이블(env='mock'|'real')을 프로세스·호스트 간 공유 캐시로
 * 쓴다. lib/db의 postgres-js sql을 그대로 재사용하므로 로컬 파일/락은 쓰지
 * 않는다 (Vercel 서버리스 환경에서도 동작).
 */

const USE_MOCK = process.env.KIWOOM_USE_MOCK === "true";
const ENV = USE_MOCK ? "mock" : "real";
const BASE_URL = USE_MOCK ? "https://mockapi.kiwoom.com" : "https://api.kiwoom.com";
const APP_KEY = process.env.KIWOOM_APP_KEY;
const SECRET_KEY = process.env.KIWOOM_SECRET_KEY;

// 만료 60초 전부터는 곧 무효화될 토큰으로 간주하고 갱신 대상으로 취급한다.
const EXPIRY_MARGIN_SEC = 60;

type TokenCache = { token: string; expiresAt: number };

declare global {
  var __kiwoomTokenCache: TokenCache | undefined;
}

function isValid(cache: TokenCache | undefined | null): cache is TokenCache {
  return !!cache && Date.now() / 1000 < cache.expiresAt - EXPIRY_MARGIN_SEC;
}

async function readSharedToken(): Promise<TokenCache | null> {
  const rows = await sql<{ access_token: string; expires_at: string }[]>`
    SELECT access_token, expires_at FROM kiwoom_token WHERE env = ${ENV}
  `;
  const row = rows[0];
  if (!row) return null;
  return { token: row.access_token, expiresAt: Number(row.expires_at) };
}

function expiresDtToEpoch(expiresDt: string): number {
  // "YYYYMMDDHHmmss" (KST) -> unix epoch seconds
  const y = Number(expiresDt.slice(0, 4));
  const mo = Number(expiresDt.slice(4, 6));
  const d = Number(expiresDt.slice(6, 8));
  const h = Number(expiresDt.slice(8, 10));
  const mi = Number(expiresDt.slice(10, 12));
  const s = Number(expiresDt.slice(12, 14));
  return Date.UTC(y, mo - 1, d, h - 9, mi, s) / 1000;
}

async function issueToken(): Promise<TokenCache> {
  const res = await fetch(`${BASE_URL}/oauth2/token`, {
    method: "POST",
    headers: { "Content-Type": "application/json;charset=UTF-8" },
    body: JSON.stringify({
      grant_type: "client_credentials",
      appkey: APP_KEY,
      secretkey: SECRET_KEY,
    }),
    cache: "no-store",
  });
  const data = await res.json();
  if (data.return_code !== 0 && data.return_code !== null && data.return_code !== undefined) {
    throw new Error(`키움 토큰 발급 실패: ${data.return_msg}`);
  }

  const cache: TokenCache = { token: data.token, expiresAt: expiresDtToEpoch(data.expires_dt) };
  await sql`
    INSERT INTO kiwoom_token (env, access_token, expires_at, updated_at)
    VALUES (${ENV}, ${cache.token}, ${cache.expiresAt}, now())
    ON CONFLICT (env) DO UPDATE
    SET access_token = EXCLUDED.access_token, expires_at = EXCLUDED.expires_at, updated_at = now()
  `;
  return cache;
}

async function getToken(): Promise<string> {
  if (isValid(global.__kiwoomTokenCache)) {
    return global.__kiwoomTokenCache.token;
  }

  const shared = await readSharedToken();
  if (isValid(shared)) {
    global.__kiwoomTokenCache = shared;
    return shared.token;
  }

  if (!APP_KEY || !SECRET_KEY) {
    throw new Error("공유 토큰 없음/만료 — 백엔드(main.py)가 갱신했는지 확인하세요.");
  }

  const issued = await issueToken();
  global.__kiwoomTokenCache = issued;
  return issued.token;
}

export type KiwoomMinuteCandle = {
  cntr_tm: string;
  open_pric: string;
  high_pric: string;
  low_pric: string;
  cur_prc: string;
  trde_qty: string;
};

/** 분봉 조회 (ka10080). date는 YYYYMMDD. */
export async function fetchMinuteCandles(stockCode: string, date: string): Promise<KiwoomMinuteCandle[]> {
  const token = await getToken();

  const res = await fetch(`${BASE_URL}/api/dostk/chart`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json;charset=UTF-8",
      authorization: `Bearer ${token}`,
      "api-id": "ka10080",
    },
    body: JSON.stringify({
      stk_cd: stockCode,
      tic_scope: "1",
      upd_stkpc_tp: "0",
      base_dt: date,
    }),
    cache: "no-store",
  });
  const data = await res.json();
  if (data.return_code !== 0) {
    throw new Error(`키움 분봉 조회 실패: ${data.return_msg}`);
  }

  return data.stk_min_pole_chart_qry ?? [];
}
