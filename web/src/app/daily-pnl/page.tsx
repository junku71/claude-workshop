import PageHeader from "@/components/layout/PageHeader";
import EmptyState from "@/components/ui/EmptyState";
import { PnlAmount, PnlPct, pnlColor } from "@/components/ui/PnlText";
import PnlLineChart from "@/components/dashboard/PnlLineChart";
import CumulativePnlChart from "@/components/daily-pnl/CumulativePnlChart";
import { getDailyPnl } from "@/queries/daily-pnl";

export const dynamic = "force-dynamic";

function formatDate(value: string) {
  return new Date(value).toLocaleDateString("ko-KR", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    weekday: "short",
  });
}

function SummaryCard({
  label,
  value,
  valueClassName,
}: {
  label: string;
  value: string;
  valueClassName?: string;
}) {
  return (
    <div className="rounded-xl border border-slate-700 bg-slate-800/50 p-4">
      <p className="text-xs text-slate-400">{label}</p>
      <p className={`text-xl font-bold ${valueClassName ?? "text-slate-200"}`}>{value}</p>
    </div>
  );
}

export default async function DailyPnlPage() {
  const rows = await getDailyPnl();

  const totalPnl = rows.reduce((sum, r) => sum + r.total_pnl, 0);
  const totalTrades = rows.reduce((sum, r) => sum + r.trade_count, 0);
  const totalWins = rows.reduce((sum, r) => sum + r.win_count, 0);
  const totalLosses = rows.reduce((sum, r) => sum + r.loss_count, 0);
  const winRate = totalWins + totalLosses > 0 ? (totalWins / (totalWins + totalLosses)) * 100 : null;
  const tradingDays = rows.length;

  const histogramData = rows.map((r) => ({ date: r.date, pnl: r.total_pnl }));
  const cumulativeData = rows.map((r) => ({ date: r.date, cumulative: r.cumulative_pnl }));
  const tableRows = [...rows].reverse();

  return (
    <div>
      <PageHeader title="일일 손익 분석" description="최근 90일 매매 성과를 분석합니다." />

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-5">
        <SummaryCard
          label="총 손익"
          value={`${totalPnl > 0 ? "+" : ""}${totalPnl.toLocaleString("ko-KR")}원`}
          valueClassName={pnlColor(totalPnl)}
        />
        <SummaryCard label="총 매매" value={totalTrades.toLocaleString("ko-KR")} valueClassName="text-blue-400" />
        <SummaryCard label="승/패" value={`${totalWins}승 ${totalLosses}패`} valueClassName="text-slate-200" />
        <SummaryCard
          label="승률"
          value={winRate === null ? "-" : `${winRate.toFixed(1)}%`}
          valueClassName={winRate === null ? "text-slate-200" : winRate >= 60 ? "text-emerald-400" : "text-amber-400"}
        />
        <SummaryCard label="거래일" value={`${tradingDays.toLocaleString("ko-KR")}일`} valueClassName="text-slate-200" />
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <PnlLineChart data={histogramData} height={250} title="일별 손익" />
        <CumulativePnlChart data={cumulativeData} height={250} />
      </div>

      <div className="rounded-lg border border-slate-700 bg-slate-800">
        {tableRows.length === 0 ? (
          <EmptyState message="일일 손익 데이터가 없습니다." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-700 text-left text-xs text-slate-400">
                  <th className="px-4 py-3 font-medium">날짜</th>
                  <th className="px-4 py-3 text-right font-medium">청산</th>
                  <th className="px-4 py-3 text-right font-medium">승</th>
                  <th className="px-4 py-3 text-right font-medium">패</th>
                  <th className="px-4 py-3 text-right font-medium">승률</th>
                  <th className="px-4 py-3 text-right font-medium">일일 손익</th>
                  <th className="px-4 py-3 text-right font-medium">평균 수익률</th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((r) => {
                  const dayWinRate = r.trade_count > 0 ? (r.win_count / r.trade_count) * 100 : null;
                  return (
                    <tr key={r.date} className="border-b border-slate-700/60 last:border-0 hover:bg-slate-700/40">
                      <td className="px-4 py-3 text-slate-200">{formatDate(r.date)}</td>
                      <td className="px-4 py-3 text-right text-slate-300">{r.trade_count.toLocaleString("ko-KR")}</td>
                      <td className="px-4 py-3 text-right text-emerald-400">{r.win_count}</td>
                      <td className="px-4 py-3 text-right text-red-400">{r.loss_count}</td>
                      <td className={`px-4 py-3 text-right ${pnlColor(r.win_count - r.loss_count)}`}>
                        {dayWinRate === null ? "-" : `${dayWinRate.toFixed(1)}%`}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <PnlAmount value={r.total_pnl} />
                      </td>
                      <td className="px-4 py-3 text-right">
                        <PnlPct value={r.avg_pnl_pct} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
