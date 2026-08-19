import PageHeader from "@/components/layout/PageHeader";
import EmptyState from "@/components/ui/EmptyState";
import { ExitReasonBadge } from "@/components/ui/Badge";
import Pagination from "@/components/ui/Pagination";
import { PnlCell } from "@/components/ui/PnlText";
import TradeFilters from "@/components/trades/TradeFilters";
import TradeRow from "@/components/trades/TradeRow";
import { styleColor } from "@/constants/trading";
import { getTrades, type TradeFilters as TradeFiltersInput } from "@/queries/trades";
import { getConditionOptions } from "@/queries/conditions";

export const dynamic = "force-dynamic";

const PAGE_SIZE = 20;

function formatDateTime(value: Date) {
  return new Date(value).toLocaleString("ko-KR", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatHoldDuration(entryTime: Date, exitTime: Date | null) {
  const end = exitTime ? new Date(exitTime) : new Date();
  const minutes = Math.max(0, Math.round((end.getTime() - new Date(entryTime).getTime()) / 60000));
  if (minutes < 60) return `${minutes}분`;
  const hours = Math.floor(minutes / 60);
  const remain = minutes % 60;
  return `${hours}시간${remain}분`;
}

type TradesSearchParams = {
  page?: string;
  dateFrom?: string;
  dateTo?: string;
  conditionId?: string;
  stockCode?: string;
  exitReason?: string;
};

export default async function TradesPage({
  searchParams,
}: {
  searchParams: Promise<TradesSearchParams>;
}) {
  const params = await searchParams;
  const page = Math.max(1, Number(params.page ?? 1) || 1);
  const filters: TradeFiltersInput = {
    dateFrom: params.dateFrom,
    dateTo: params.dateTo,
    conditionId: params.conditionId,
    stockCode: params.stockCode,
    exitReason: params.exitReason,
  };

  const [{ rows, totalCount }, conditions] = await Promise.all([
    getTrades(page, PAGE_SIZE, filters),
    getConditionOptions(),
  ]);

  return (
    <div>
      <PageHeader title="매매기록" description="체결된 매매 내역을 확인합니다." />

      <TradeFilters conditions={conditions} />

      <div className="overflow-x-auto rounded-xl border border-slate-700 bg-slate-800/50">
        {rows.length === 0 ? (
          <EmptyState message="매매 기록이 없습니다." />
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-700 text-left text-xs text-slate-500">
                <th className="px-4 py-3 font-medium">종목</th>
                <th className="px-4 py-3 font-medium">조건식</th>
                <th className="px-4 py-3 font-medium text-right">매입가</th>
                <th className="px-4 py-3 font-medium text-right">매도가</th>
                <th className="px-4 py-3 font-medium text-right">수량</th>
                <th className="px-4 py-3 font-medium text-right">손익</th>
                <th className="px-4 py-3 font-medium">청산사유</th>
                <th className="px-4 py-3 font-medium text-right">보유시간</th>
                <th className="px-4 py-3 font-medium text-right">진입시각</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <TradeRow key={t.id} id={t.id}>
                  <td className="px-4 py-3">
                    <span className="text-slate-200">{t.stock_name ?? t.stock_code}</span>
                    <span className="ml-1 text-xs text-slate-500">{t.stock_code}</span>
                  </td>
                  <td className={`px-4 py-3 ${styleColor(t.style)}`}>{t.condition_name ?? "-"}</td>
                  <td className="px-4 py-3 text-right text-slate-200">{t.entry_price.toLocaleString("ko-KR")}원</td>
                  <td className="px-4 py-3 text-right">
                    {t.exit_price === null ? (
                      <span className="text-amber-400">보유중</span>
                    ) : (
                      <span className="text-slate-200">{t.exit_price.toLocaleString("ko-KR")}원</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right text-slate-300">{t.quantity.toLocaleString("ko-KR")}</td>
                  <td className="px-4 py-3 text-right">
                    <PnlCell pct={t.pnl_pct === null ? null : Number(t.pnl_pct)} amount={t.pnl_amount} />
                  </td>
                  <td className="px-4 py-3">
                    <ExitReasonBadge reason={t.exit_reason} />
                  </td>
                  <td className="px-4 py-3 text-right text-xs text-slate-400">
                    {formatHoldDuration(t.entry_time, t.exit_time)}
                  </td>
                  <td className="px-4 py-3 text-right text-xs text-slate-400">{formatDateTime(t.entry_time)}</td>
                </TradeRow>
              ))}
            </tbody>
          </table>
        )}
        <Pagination
          page={page}
          pageSize={PAGE_SIZE}
          totalCount={totalCount}
          basePath="/trades"
          searchParams={{
            dateFrom: params.dateFrom,
            dateTo: params.dateTo,
            conditionId: params.conditionId,
            stockCode: params.stockCode,
            exitReason: params.exitReason,
          }}
        />
      </div>
    </div>
  );
}
