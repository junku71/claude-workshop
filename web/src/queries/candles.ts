import { fetchMinuteCandles } from "@/lib/kiwoom";

export type Candle = {
  candle_time: string; // ISO 문자열 (+09:00, KST)
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

function toBaseDt(entryTime: Date): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(entryTime);
  const y = parts.find((p) => p.type === "year")!.value;
  const m = parts.find((p) => p.type === "month")!.value;
  const d = parts.find((p) => p.type === "day")!.value;
  return `${y}${m}${d}`;
}

function cntrTmToIso(cntrTm: string): string {
  const y = cntrTm.slice(0, 4);
  const mo = cntrTm.slice(4, 6);
  const d = cntrTm.slice(6, 8);
  const h = cntrTm.slice(8, 10);
  const mi = cntrTm.slice(10, 12);
  return `${y}-${mo}-${d}T${h}:${mi}:00+09:00`;
}

/** 진입일 당일 1분봉을 조회한다. 키움 API 실패 시 빈 배열을 반환한다 (페이지는 죽지 않게). */
export async function getCandlesForTrade(stockCode: string, entryTime: Date): Promise<Candle[]> {
  try {
    const rows = await fetchMinuteCandles(stockCode, toBaseDt(entryTime));

    return rows
      .map((r) => ({
        candle_time: cntrTmToIso(r.cntr_tm),
        open: Math.abs(parseInt(r.open_pric, 10)),
        high: Math.abs(parseInt(r.high_pric, 10)),
        low: Math.abs(parseInt(r.low_pric, 10)),
        close: Math.abs(parseInt(r.cur_prc, 10)),
        volume: Math.abs(parseInt(r.trde_qty, 10)),
      }))
      .filter((c) => c.open > 0 && c.close > 0)
      .sort((a, b) => a.candle_time.localeCompare(b.candle_time));
  } catch (err) {
    console.error("getCandlesForTrade: 키움 분봉 조회 실패", err);
    return [];
  }
}
