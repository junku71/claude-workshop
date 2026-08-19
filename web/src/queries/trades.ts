import { sql } from "@/lib/db";

export type TradeRow = {
  id: string;
  stock_code: string;
  stock_name: string | null;
  entry_price: number;
  quantity: number;
  entry_time: Date;
  exit_price: number | null;
  exit_time: Date | null;
  exit_reason: string | null;
  pnl_amount: number | null;
  pnl_pct: string | null;
  condition_name: string | null;
  style: string | null;
};

export type TradeFilters = {
  dateFrom?: string;
  dateTo?: string;
  conditionId?: string;
  stockCode?: string;
  exitReason?: string;
};

function whereClause(filters: TradeFilters) {
  return sql`
    WHERE 1=1
    ${filters.dateFrom ? sql`AND t.entry_time >= (${filters.dateFrom}::date)::timestamp AT TIME ZONE 'Asia/Seoul'` : sql``}
    ${filters.dateTo ? sql`AND t.entry_time < (${filters.dateTo}::date + 1)::timestamp AT TIME ZONE 'Asia/Seoul'` : sql``}
    ${filters.conditionId ? sql`AND t.condition_id = ${Number(filters.conditionId)}` : sql``}
    ${filters.stockCode ? sql`AND t.stock_code = ${filters.stockCode}` : sql``}
    ${filters.exitReason ? sql`AND t.exit_reason = ${filters.exitReason}` : sql``}
  `;
}

export type StrategyJson = {
  target_pct?: number;
  stop_pct?: number;
  max_hold_min?: number;
  skip_after_hour?: number;
  style?: string;
  trailing_activate_pct?: number | null;
  trailing_drop_pct?: number | null;
};

export type TradeDetail = {
  id: string;
  stock_code: string;
  stock_name: string | null;
  entry_price: number;
  quantity: number;
  entry_time: Date;
  exit_price: number | null;
  exit_time: Date | null;
  exit_reason: string | null;
  pnl_amount: number | null;
  pnl_pct: string | null;
  exchange: string | null;
  strategy_json: StrategyJson | null;
  condition_name: string | null;
  style: string | null;
  ai_summary: string | null;
};

export type SellOrderDetail = {
  id: string;
  order_no: string;
  quantity: number;
  target_price: number;
  status: "체결" | "취소" | "대기";
};

export type TradeMarker = {
  buyTime: Date;
  buyPrice: number;
  sellTime: Date | null;
  sellPrice: number | null;
  exitReason: string | null;
  targetLine: number | null;
  stopLine: number | null;
  pnlPct: number | null;
  pnlAmount: number | null;
  aiSummary: string | null;
  conditionName: string | null;
};

export async function getTradeById(
  id: number,
): Promise<{ trade: TradeDetail | null; sellOrders: SellOrderDetail[]; marker: TradeMarker | null }> {
  const [tradeRows, sellOrderRows] = await Promise.all([
    sql<TradeDetail[]>`
      SELECT
        t.id, t.stock_code, t.stock_name, t.entry_price, t.quantity,
        t.entry_time, t.exit_price, t.exit_time, t.exit_reason,
        t.pnl_amount, t.pnl_pct, t.exchange, t.strategy_json,
        c.name AS condition_name, c.style,
        s.ai_summary
      FROM trades t
      LEFT JOIN hts_conditions c ON c.id = t.condition_id
      LEFT JOIN signals s ON s.id = t.signal_id
      WHERE t.id = ${id}
    `,
    sql<{ id: string; order_no: string; quantity: number; target_price: number }[]>`
      SELECT id, order_no, quantity, target_price
      FROM sell_orders
      WHERE trade_id = ${id}
      ORDER BY target_price ASC
    `,
  ]);

  const trade = tradeRows[0] ?? null;
  if (!trade) {
    return { trade: null, sellOrders: [], marker: null };
  }

  // sell_orders에는 체결 상태 컬럼이 없어, 청산 여부/청산가로 최선 추정한다:
  // 트레이드가 아직 열려 있으면 전부 대기, 닫혔으면 청산가와 일치하는 주문만 체결로 본다.
  const sellOrders: SellOrderDetail[] = sellOrderRows.map((o) => ({
    ...o,
    status: trade.exit_time === null ? "대기" : o.target_price === trade.exit_price ? "체결" : "취소",
  }));

  const strategy = trade.strategy_json;
  const marker: TradeMarker = {
    buyTime: trade.entry_time,
    buyPrice: trade.entry_price,
    sellTime: trade.exit_time,
    sellPrice: trade.exit_price,
    exitReason: trade.exit_reason,
    targetLine: strategy?.target_pct !== undefined ? trade.entry_price * (1 + strategy.target_pct / 100) : null,
    stopLine: strategy?.stop_pct !== undefined ? trade.entry_price * (1 + strategy.stop_pct / 100) : null,
    pnlPct: trade.pnl_pct === null ? null : Number(trade.pnl_pct),
    pnlAmount: trade.pnl_amount,
    aiSummary: trade.ai_summary,
    conditionName: trade.condition_name,
  };

  return { trade, sellOrders, marker };
}

export async function getTrades(page: number, pageSize: number, filters: TradeFilters = {}) {
  const offset = (page - 1) * pageSize;

  const [rows, countRows] = await Promise.all([
    sql<TradeRow[]>`
      SELECT
        t.id, t.stock_code, t.stock_name, t.entry_price, t.quantity,
        t.entry_time, t.exit_price, t.exit_time, t.exit_reason,
        t.pnl_amount, t.pnl_pct,
        c.name AS condition_name, c.style
      FROM trades t
      LEFT JOIN hts_conditions c ON c.id = t.condition_id
      ${whereClause(filters)}
      ORDER BY t.entry_time DESC
      LIMIT ${pageSize} OFFSET ${offset}
    `,
    sql<{ count: string }[]>`
      SELECT count(*)::text AS count
      FROM trades t
      ${whereClause(filters)}
    `,
  ]);

  return {
    rows,
    totalCount: Number(countRows[0]?.count ?? 0),
  };
}
