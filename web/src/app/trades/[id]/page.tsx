import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";
import CandlestickChart from "@/components/charts/CandlestickChart";
import { ExitReasonBadge } from "@/components/ui/Badge";
import { PnlAmount, PnlPct } from "@/components/ui/PnlText";
import { styleColor } from "@/constants/trading";
import { getCandlesForTrade } from "@/queries/candles";
import { getTradeById } from "@/queries/trades";

export const dynamic = "force-dynamic";

function formatKRW(value: number | null | undefined): string {
  if (value === null || value === undefined) return "-";
  return `${value.toLocaleString("ko-KR")}원`;
}

function formatKST(value: Date | null | undefined): string {
  if (!value) return "-";
  return new Date(value).toLocaleString("ko-KR", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatHoldDuration(entryTime: Date, exitTime: Date | null): string {
  const end = exitTime ? new Date(exitTime) : new Date();
  const minutes = Math.max(0, Math.round((end.getTime() - new Date(entryTime).getTime()) / 60000));
  if (minutes < 60) return `${minutes}분`;
  const hours = Math.floor(minutes / 60);
  const remain = minutes % 60;
  return `${hours}시간${remain}분`;
}

const SELL_STATUS_STYLES: Record<string, string> = {
  체결: "bg-emerald-900/60 text-emerald-300",
  취소: "bg-slate-700 text-slate-400",
  대기: "bg-amber-900/60 text-amber-300",
};

function InfoCard({ title, rows }: { title: string; rows: { label: string; value: ReactNode }[] }) {
  return (
    <div className="rounded-xl border border-slate-700 bg-slate-800/50 p-4">
      <h3 className="mb-3 text-sm font-semibold text-slate-300">{title}</h3>
      <dl className="space-y-2 text-sm">
        {rows.map((row) => (
          <div key={row.label} className="flex justify-between gap-4">
            <dt className="text-slate-500">{row.label}</dt>
            <dd className="text-right text-slate-200">{row.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export default async function TradeDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { trade, sellOrders, marker } = await getTradeById(Number(id));

  if (!trade) notFound();

  const candles = await getCandlesForTrade(trade.stock_code, trade.entry_time);
  const strategy = trade.strategy_json;

  return (
    <div>
      <Link href="/trades" className="text-sm text-slate-400 hover:text-slate-200">
        ← 매매 내역
      </Link>

      <div className="mt-2 mb-4">
        <h1 className="text-xl font-semibold text-slate-100">
          {trade.stock_name ?? trade.stock_code} <span className="text-slate-500">({trade.stock_code})</span>
        </h1>
        <p className="text-sm text-slate-500">
          Trade #{trade.id} | {formatKST(trade.entry_time)}
        </p>
      </div>

      <CandlestickChart candles={candles} marker={marker} />

      <div className="mt-4 flex flex-wrap items-center gap-6 rounded-xl border border-slate-700 bg-slate-800/50 p-4">
        <div>
          <p className="text-xs text-slate-500">수익률</p>
          <p className="text-2xl font-semibold">
            <PnlPct value={trade.pnl_pct === null ? null : Number(trade.pnl_pct)} />
          </p>
        </div>
        <div>
          <p className="text-xs text-slate-500">손익금</p>
          <p className="text-2xl font-semibold">
            <PnlAmount value={trade.pnl_amount} />
          </p>
        </div>
        <div>
          <p className="text-xs text-slate-500">청산사유</p>
          <ExitReasonBadge reason={trade.exit_reason} />
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <InfoCard
          title="종목 정보"
          rows={[
            { label: "종목코드", value: trade.stock_code },
            { label: "거래소", value: trade.exchange ?? "-" },
            {
              label: "조건식",
              value: <span className={styleColor(trade.style)}>{trade.condition_name ?? "-"}</span>,
            },
            { label: "전략스타일", value: strategy?.style ?? trade.style ?? "-" },
            { label: "분할매수 차수", value: "-" },
            { label: "주문번호", value: "-" },
          ]}
        />
        <InfoCard
          title="매매 정보"
          rows={[
            { label: "매입가", value: formatKRW(trade.entry_price) },
            { label: "매도가", value: trade.exit_price === null ? "보유중" : formatKRW(trade.exit_price) },
            { label: "수량", value: `${trade.quantity.toLocaleString("ko-KR")}주` },
            { label: "매매금액", value: formatKRW(trade.entry_price * trade.quantity) },
            { label: "보유시간", value: formatHoldDuration(trade.entry_time, trade.exit_time) },
            { label: "고점", value: "-" },
          ]}
        />
        <InfoCard
          title="전략 파라미터"
          rows={[
            { label: "목표가%", value: strategy?.target_pct !== undefined ? `${strategy.target_pct}%` : "-" },
            { label: "손절가%", value: strategy?.stop_pct !== undefined ? `${strategy.stop_pct}%` : "-" },
            { label: "최대보유분", value: strategy?.max_hold_min !== undefined ? `${strategy.max_hold_min}분` : "-" },
            {
              label: "트레일링",
              value:
                strategy?.trailing_activate_pct != null
                  ? `활성 ${strategy.trailing_activate_pct}% / 하락 ${strategy.trailing_drop_pct}%`
                  : "비활성",
            },
          ]}
        />
      </div>

      {sellOrders.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-slate-700 bg-slate-800/50">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-700 text-left text-xs text-slate-500">
                <th className="px-4 py-3 font-medium">주문번호</th>
                <th className="px-4 py-3 font-medium text-right">수량</th>
                <th className="px-4 py-3 font-medium text-right">목표가</th>
                <th className="px-4 py-3 font-medium">상태</th>
              </tr>
            </thead>
            <tbody>
              {sellOrders.map((order) => (
                <tr key={order.id} className="border-b border-slate-700/50 last:border-0">
                  <td className="px-4 py-3 text-slate-300">{order.order_no}</td>
                  <td className="px-4 py-3 text-right text-slate-300">{order.quantity.toLocaleString("ko-KR")}</td>
                  <td className="px-4 py-3 text-right text-slate-300">{formatKRW(order.target_price)}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${SELL_STATUS_STYLES[order.status]}`}
                    >
                      {order.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
