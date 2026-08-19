import { sql } from "@/lib/db";

// 일일 손익 통계는 한국 시간(Asia/Seoul) 기준 날짜로 집계한다.
const TODAY_START = sql`((now() AT TIME ZONE 'Asia/Seoul')::date) AT TIME ZONE 'Asia/Seoul'`;
const RANGE_DAYS = 90;

export type DailyPnlRow = {
  date: string;
  trade_count: number;
  win_count: number;
  loss_count: number;
  total_pnl: number;
  avg_pnl_pct: number | null;
  cumulative_pnl: number;
};

// 최근 90일간 일별 매매 집계(과거 -> 최근 순). cumulative_pnl은 window function으로 계산한다.
export async function getDailyPnl(): Promise<DailyPnlRow[]> {
  return sql<DailyPnlRow[]>`
    WITH daily AS (
      SELECT
        (exit_time AT TIME ZONE 'Asia/Seoul')::date AS date,
        count(*)::int AS trade_count,
        count(*) FILTER (WHERE pnl_amount > 0)::int AS win_count,
        count(*) FILTER (WHERE pnl_amount <= 0)::int AS loss_count,
        coalesce(sum(pnl_amount), 0)::int AS total_pnl,
        avg(pnl_pct)::float8 AS avg_pnl_pct
      FROM trades
      WHERE exit_time IS NOT NULL
        AND exit_time >= ${TODAY_START} - (interval '1 day' * ${RANGE_DAYS})
      GROUP BY 1
    )
    SELECT
      date::text AS date,
      trade_count,
      win_count,
      loss_count,
      total_pnl,
      avg_pnl_pct,
      sum(total_pnl) OVER (ORDER BY date)::int AS cumulative_pnl
    FROM daily
    ORDER BY date ASC
  `;
}
