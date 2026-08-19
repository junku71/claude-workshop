import PageHeader from "@/components/layout/PageHeader";
import EmptyState from "@/components/ui/EmptyState";
import { ExitReasonBadge } from "@/components/ui/Badge";
import { PnlCell, pnlBgColor, pnlColor } from "@/components/ui/PnlText";
import PnlLineChart from "@/components/dashboard/PnlLineChart";
import OpenPositions from "@/components/dashboard/OpenPositions";
import {
  getDailyPnl30d,
  getOpenPositions,
  getRecentTrades,
  getTodaySignalCount,
  getTodayTradeStats,
} from "@/queries/dashboard";

export const dynamic = "force-dynamic";

function StatCard({
  label,
  value,
  valueClassName,
  sub,
  className,
}: {
  label: string;
  value: string;
  valueClassName?: string;
  sub?: string;
  className?: string;
}) {
  return (
    <div className={`rounded-xl border border-slate-700 p-5 ${className ?? "bg-slate-800"}`}>
      <p className="text-xs font-medium text-slate-400">{label}</p>
      <p className={`mt-2 text-2xl font-bold ${valueClassName ?? "text-white"}`}>{value}</p>
      {sub && <p className="mt-1 text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

function formatSeoulDate(date: Date, options: Intl.DateTimeFormatOptions) {
  return date.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", ...options });
}

export default async function DashboardPage() {
  const [todaySignalCount, openPositions, todayStats, recentTrades, dailyPnl] = await Promise.all([
    getTodaySignalCount(),
    getOpenPositions(),
    getTodayTradeStats(),
    getRecentTrades(10),
    getDailyPnl30d(),
  ]);

  const totalTrades = todayStats.win_count + todayStats.loss_count;
  const winRate = totalTrades > 0 ? (todayStats.win_count / totalTrades) * 100 : null;

  return (
    <div>
      <PageHeader title="대시보드" description="오늘의 매매 현황 요약" />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard
          label="오늘 신호"
          value={todaySignalCount.toLocaleString("ko-KR")}
          valueClassName="text-blue-400"
          sub="건 탐지됨"
        />
        <StatCard
          label="보유 포지션"
          value={openPositions.length.toLocaleString("ko-KR")}
          valueClassName="text-amber-400"
          sub="종목 보유 중"
        />
        <StatCard
          label="일일 손익"
          value={`${todayStats.total_pnl > 0 ? "+" : ""}${todayStats.total_pnl.toLocaleString("ko-KR")}원`}
          valueClassName={pnlColor(todayStats.total_pnl)}
          className={pnlBgColor(todayStats.total_pnl)}
        />
        <StatCard
          label="승/패"
          value={`${todayStats.win_count}승 ${todayStats.loss_count}패`}
          valueClassName={pnlColor(todayStats.win_count - todayStats.loss_count)}
          sub={winRate === null ? "-" : `승률 ${winRate.toFixed(1)}%`}
        />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <PnlLineChart data={dailyPnl} />
        <OpenPositions positions={openPositions} />
      </div>

      <div className="mt-6 rounded-xl border border-slate-700 bg-slate-800/50 p-4">
        <h2 className="mb-3 text-sm font-semibold text-slate-300">최근 매매</h2>
        {recentTrades.length === 0 ? (
          <EmptyState message="최근 매매 내역이 없습니다." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-700 text-left text-xs text-slate-500">
                  <th className="py-2 font-medium">종목</th>
                  <th className="py-2 font-medium">조건식</th>
                  <th className="py-2 text-right font-medium">매입가</th>
                  <th className="py-2 text-right font-medium">청산가</th>
                  <th className="py-2 text-right font-medium">손익</th>
                  <th className="py-2 text-right font-medium">청산사유</th>
                  <th className="py-2 text-right font-medium">시각</th>
                </tr>
              </thead>
              <tbody>
                {recentTrades.map((t) => (
                  <tr key={t.id} className="border-b border-slate-700/50 hover:bg-slate-700/30">
                    <td className="py-2.5">
                      <p className="text-slate-200">{t.stock_name ?? t.stock_code}</p>
                      <p className="text-xs text-slate-500">{t.stock_code}</p>
                    </td>
                    <td className="py-2.5 text-slate-400">{t.condition_name ?? "-"}</td>
                    <td className="py-2.5 text-right text-slate-300">
                      {t.entry_price.toLocaleString("ko-KR")}원
                    </td>
                    <td className="py-2.5 text-right text-slate-300">
                      {t.exit_price === null ? "-" : `${t.exit_price.toLocaleString("ko-KR")}원`}
                    </td>
                    <td className="py-2.5 text-right">
                      <PnlCell pct={t.pnl_pct === null ? null : Number(t.pnl_pct)} amount={t.pnl_amount} />
                    </td>
                    <td className="py-2.5 text-right">
                      <ExitReasonBadge reason={t.exit_reason} />
                    </td>
                    <td className="py-2.5 text-right text-slate-500">
                      {t.exit_time === null ? "-" : formatSeoulDate(t.exit_time, { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
