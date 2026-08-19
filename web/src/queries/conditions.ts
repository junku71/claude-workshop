import { sql } from "@/lib/db";

export type ConditionOption = {
  id: number;
  name: string;
};

export async function getConditionOptions() {
  return sql<ConditionOption[]>`
    SELECT id, name FROM hts_conditions ORDER BY name
  `;
}

export type ConditionPerformanceDetail = {
  condition_id: number;
  condition_name: string;
  style: string | null;
  total_trades: string;
  exit_count: string;
  win_count: string;
  loss_count: string;
  total_pnl: string;
  max_pnl_pct: string | null;
  min_pnl_pct: string | null;
  target_count: string;
  stop_loss_count: string;
  trailing_stop_count: string;
  time_limit_count: string;
  signal_count: string;
  buy_count: string;
  skip_count: string;
  first_signal_time: Date | null;
  last_signal_time: Date | null;
};

export async function getConditionPerformanceDetail() {
  return sql<ConditionPerformanceDetail[]>`
    WITH signal_stats AS (
      SELECT
        condition_id,
        count(*) AS signal_count,
        count(*) FILTER (WHERE ai_action = 'BUY') AS buy_count,
        count(*) FILTER (WHERE ai_action = 'SKIP') AS skip_count,
        min(signal_time) AS first_signal_time,
        max(signal_time) AS last_signal_time
      FROM signals
      GROUP BY condition_id
    ),
    trade_stats AS (
      SELECT
        condition_id,
        count(*) AS total_trades,
        count(*) FILTER (WHERE exit_time IS NOT NULL) AS exit_count,
        count(*) FILTER (WHERE exit_time IS NOT NULL AND pnl_amount > 0) AS win_count,
        count(*) FILTER (WHERE exit_time IS NOT NULL AND pnl_amount <= 0) AS loss_count,
        coalesce(sum(pnl_amount) FILTER (WHERE exit_time IS NOT NULL), 0) AS total_pnl,
        max(pnl_pct) FILTER (WHERE exit_time IS NOT NULL) AS max_pnl_pct,
        min(pnl_pct) FILTER (WHERE exit_time IS NOT NULL) AS min_pnl_pct,
        count(*) FILTER (WHERE exit_reason = 'TARGET') AS target_count,
        count(*) FILTER (WHERE exit_reason = 'STOP_LOSS') AS stop_loss_count,
        count(*) FILTER (WHERE exit_reason = 'TRAILING_STOP') AS trailing_stop_count,
        count(*) FILTER (WHERE exit_reason = 'TIME_LIMIT') AS time_limit_count
      FROM trades
      GROUP BY condition_id
    )
    SELECT
      hc.id AS condition_id,
      hc.name AS condition_name,
      hc.style,
      coalesce(ts.total_trades, 0) AS total_trades,
      coalesce(ts.exit_count, 0) AS exit_count,
      coalesce(ts.win_count, 0) AS win_count,
      coalesce(ts.loss_count, 0) AS loss_count,
      coalesce(ts.total_pnl, 0) AS total_pnl,
      ts.max_pnl_pct,
      ts.min_pnl_pct,
      coalesce(ts.target_count, 0) AS target_count,
      coalesce(ts.stop_loss_count, 0) AS stop_loss_count,
      coalesce(ts.trailing_stop_count, 0) AS trailing_stop_count,
      coalesce(ts.time_limit_count, 0) AS time_limit_count,
      coalesce(ss.signal_count, 0) AS signal_count,
      coalesce(ss.buy_count, 0) AS buy_count,
      coalesce(ss.skip_count, 0) AS skip_count,
      ss.first_signal_time,
      ss.last_signal_time
    FROM hts_conditions hc
    LEFT JOIN signal_stats ss ON ss.condition_id = hc.id
    LEFT JOIN trade_stats ts ON ts.condition_id = hc.id
    ORDER BY total_pnl DESC
  `;
}
