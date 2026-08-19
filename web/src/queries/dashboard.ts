import { sql } from "@/lib/db";

// 대시보드 통계는 한국 시간(Asia/Seoul) 기준 "오늘"을 사용한다.
const TODAY_START = sql`((now() AT TIME ZONE 'Asia/Seoul')::date) AT TIME ZONE 'Asia/Seoul'`;

export type OpenPosition = {
  id: string;
  stock_code: string;
  stock_name: string | null;
  entry_price: number;
  quantity: number;
  entry_time: Date;
};

export type RecentTrade = {
  id: string;
  stock_code: string;
  stock_name: string | null;
  condition_name: string | null;
  entry_price: number;
  exit_price: number | null;
  exit_reason: string | null;
  exit_time: Date | null;
  pnl_amount: number | null;
  pnl_pct: string | null;
};

export type TodayTradeStats = {
  win_count: number;
  loss_count: number;
  total_pnl: number;
};

export type DailyPnlPoint = {
  date: string;
  pnl: number;
};

export async function getTodaySignalCount(): Promise<number> {
  const rows = await sql<{ count: string }[]>`
    SELECT count(*)::text AS count
    FROM signals
    WHERE signal_time >= ${TODAY_START}
  `;
  return Number(rows[0]?.count ?? 0);
}

export async function getOpenPositions(): Promise<OpenPosition[]> {
  return sql<OpenPosition[]>`
    SELECT id, stock_code, stock_name, entry_price, quantity, entry_time
    FROM v_open_positions
    ORDER BY entry_time DESC
  `;
}

export async function getTodayTradeStats(): Promise<TodayTradeStats> {
  const rows = await sql<TodayTradeStats[]>`
    SELECT
      count(*) FILTER (WHERE pnl_amount > 0)::int AS win_count,
      count(*) FILTER (WHERE pnl_amount <= 0)::int AS loss_count,
      coalesce(sum(pnl_amount), 0)::int AS total_pnl
    FROM trades
    WHERE entry_time >= ${TODAY_START} AND exit_time IS NOT NULL
  `;
  return rows[0] ?? { win_count: 0, loss_count: 0, total_pnl: 0 };
}

export async function getRecentTrades(limit: number): Promise<RecentTrade[]> {
  return sql<RecentTrade[]>`
    SELECT
      t.id, t.stock_code, t.stock_name, t.entry_price, t.exit_price,
      t.exit_reason, t.exit_time, t.pnl_amount, t.pnl_pct,
      c.name AS condition_name
    FROM trades t
    LEFT JOIN hts_conditions c ON c.id = t.condition_id
    WHERE t.exit_time IS NOT NULL
    ORDER BY t.exit_time DESC
    LIMIT ${limit}
  `;
}

export async function getDailyPnl30d(): Promise<DailyPnlPoint[]> {
  const rows = await sql<{ date: string; pnl: number }[]>`
    SELECT
      (exit_time AT TIME ZONE 'Asia/Seoul')::date::text AS date,
      sum(pnl_amount)::int AS pnl
    FROM trades
    WHERE exit_time >= ${TODAY_START} - interval '30 days'
    GROUP BY 1
    ORDER BY 1
  `;
  return rows;
}
