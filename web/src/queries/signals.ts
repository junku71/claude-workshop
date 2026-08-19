import { sql } from "@/lib/db";

export type SignalRow = {
  id: string;
  stock_code: string;
  stock_name: string | null;
  condition_name: string | null;
  signal_price: number | null;
  signal_change_pct: string | null;
  volume: string | null;
  signal_time: Date;
  ai_action: string | null;
  ai_summary: string | null;
  ai_latency_ms: number | null;
};

export type SignalFilters = {
  startDate?: string;
  endDate?: string;
  conditionId?: number;
  aiAction?: string;
  stockCode?: string;
};

export async function getSignals(page: number, pageSize: number, filters: SignalFilters = {}) {
  const offset = (page - 1) * pageSize;
  const { startDate, endDate, conditionId, aiAction, stockCode } = filters;

  const whereClause = sql`
    WHERE 1=1
    ${startDate ? sql`AND signal_time >= ${startDate}::date` : sql``}
    ${endDate ? sql`AND signal_time < (${endDate}::date + interval '1 day')` : sql``}
    ${conditionId ? sql`AND condition_id = ${conditionId}` : sql``}
    ${aiAction ? sql`AND ai_action = ${aiAction}` : sql``}
    ${stockCode ? sql`AND stock_code ILIKE ${`%${stockCode}%`}` : sql``}
  `;

  const [rows, countRows] = await Promise.all([
    sql<SignalRow[]>`
      SELECT
        id, stock_code, stock_name, condition_name, signal_price,
        signal_change_pct, volume, signal_time, ai_action, ai_summary, ai_latency_ms
      FROM signals
      ${whereClause}
      ORDER BY signal_time DESC
      LIMIT ${pageSize} OFFSET ${offset}
    `,
    sql<{ count: string }[]>`SELECT count(*)::text AS count FROM signals ${whereClause}`,
  ]);

  return {
    rows,
    totalCount: Number(countRows[0]?.count ?? 0),
  };
}
