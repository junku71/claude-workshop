import PageHeader from "@/components/layout/PageHeader";
import EmptyState from "@/components/ui/EmptyState";
import { pnlColor } from "@/components/ui/PnlText";
import { styleColor } from "@/constants/trading";
import { getConditionPerformanceDetail } from "@/queries/conditions";

export const dynamic = "force-dynamic";

function winRateColor(winRate: number | null): string {
  if (winRate === null) return "text-slate-400";
  if (winRate >= 60) return "text-emerald-400";
  if (winRate >= 40) return "text-amber-400";
  return "text-red-400";
}

function formatSeoulDate(date: Date): string {
  return date.toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit" });
}

export default async function ConditionsPage() {
  const rows = await getConditionPerformanceDetail();

  return (
    <div>
      <PageHeader title="조건식" description="조건식별 매매 성과를 확인합니다." />

      {rows.length === 0 ? (
        <div className="rounded-lg border border-slate-700 bg-slate-800">
          <EmptyState message="조건식 성과 데이터가 없습니다." />
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {rows.map((c) => {
            const totalTrades = Number(c.total_trades);
            const exitCount = Number(c.exit_count);
            const winCount = Number(c.win_count);
            const lossCount = Number(c.loss_count);
            const totalPnl = Number(c.total_pnl);
            const winRate = exitCount > 0 ? (winCount / exitCount) * 100 : null;
            const maxPnlPct = c.max_pnl_pct === null ? null : Number(c.max_pnl_pct);
            const minPnlPct = c.min_pnl_pct === null ? null : Number(c.min_pnl_pct);

            return (
              <div key={c.condition_id} className="rounded-xl border border-slate-700 bg-slate-800/50 p-5">
                <div className="flex items-baseline justify-between">
                  <h2 className="text-base font-semibold text-white">{c.condition_name}</h2>
                  <span className={`text-xs ${styleColor(c.style)}`}>{c.style ?? "기본"}</span>
                </div>

                <div className="mt-4 grid grid-cols-3 gap-3">
                  <div>
                    <p className="text-lg font-bold text-blue-400">{totalTrades.toLocaleString("ko-KR")}</p>
                    <p className="text-xs text-slate-500">매매 수</p>
                  </div>
                  <div>
                    <p className={`text-lg font-bold ${winRateColor(winRate)}`}>
                      {winRate === null ? "-" : `${winRate.toFixed(1)}%`}
                    </p>
                    <p className="text-xs text-slate-500">승률</p>
                  </div>
                  <div>
                    <p className={`text-lg font-bold ${pnlColor(totalPnl)}`}>
                      {totalPnl > 0 ? "+" : ""}
                      {totalPnl.toLocaleString("ko-KR")}원
                    </p>
                    <p className="text-xs text-slate-500">총 손익</p>
                  </div>
                </div>

                <div className="mt-4 flex gap-4 text-xs">
                  <span className="text-slate-200">신호 {Number(c.signal_count).toLocaleString("ko-KR")}</span>
                  <span className="text-emerald-400">BUY {Number(c.buy_count).toLocaleString("ko-KR")}</span>
                  <span className="text-slate-400">SKIP {Number(c.skip_count).toLocaleString("ko-KR")}</span>
                </div>

                <div className="mt-2 flex gap-4 text-xs">
                  <span className="text-slate-200">청산 {exitCount.toLocaleString("ko-KR")}</span>
                  <span className="text-emerald-400">{winCount.toLocaleString("ko-KR")}W</span>
                  <span className="text-red-400">{lossCount.toLocaleString("ko-KR")}L</span>
                </div>

                <div className="mt-2 flex gap-4 text-xs">
                  <span className="text-emerald-400">
                    최고 {maxPnlPct === null ? "-" : `+${maxPnlPct.toFixed(2)}%`}
                  </span>
                  <span className="text-red-400">
                    최저 {minPnlPct === null ? "-" : `${minPnlPct.toFixed(2)}%`}
                  </span>
                </div>

                <div className="mt-3 grid grid-cols-2 gap-1 border-t border-slate-700 pt-3 text-xs">
                  <span className="text-slate-400">목표가 {Number(c.target_count).toLocaleString("ko-KR")}</span>
                  <span className="text-slate-400">손절 {Number(c.stop_loss_count).toLocaleString("ko-KR")}</span>
                  <span className="text-slate-400">트레일링 {Number(c.trailing_stop_count).toLocaleString("ko-KR")}</span>
                  <span className="text-slate-400">시간초과 {Number(c.time_limit_count).toLocaleString("ko-KR")}</span>
                </div>

                <p className="mt-3 text-xs text-slate-600">
                  {c.first_signal_time === null || c.last_signal_time === null
                    ? "기간 데이터 없음"
                    : `${formatSeoulDate(c.first_signal_time)} ~ ${formatSeoulDate(c.last_signal_time)}`}
                </p>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
