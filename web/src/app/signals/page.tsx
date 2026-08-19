import PageHeader from "@/components/layout/PageHeader";
import EmptyState from "@/components/ui/EmptyState";
import { ActionBadge } from "@/components/ui/Badge";
import Pagination from "@/components/ui/Pagination";
import SignalFilters from "@/components/signals/SignalFilters";
import { getSignals } from "@/queries/signals";
import { getConditionOptions } from "@/queries/conditions";

export const dynamic = "force-dynamic";

const PAGE_SIZE = 30;

function formatTime(value: Date) {
  return new Date(value).toLocaleTimeString("ko-KR", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

type SignalsSearchParams = {
  page?: string;
  startDate?: string;
  endDate?: string;
  conditionId?: string;
  aiAction?: string;
  stockCode?: string;
};

export default async function SignalsPage({
  searchParams,
}: {
  searchParams: Promise<SignalsSearchParams>;
}) {
  const params = await searchParams;
  const page = Math.max(1, Number(params.page ?? 1) || 1);
  const filters = {
    startDate: params.startDate || undefined,
    endDate: params.endDate || undefined,
    conditionId: params.conditionId ? Number(params.conditionId) : undefined,
    aiAction: params.aiAction || undefined,
    stockCode: params.stockCode || undefined,
  };

  const [{ rows, totalCount }, conditions] = await Promise.all([
    getSignals(page, PAGE_SIZE, filters),
    getConditionOptions(),
  ]);

  return (
    <div>
      <PageHeader title="신호목록" description="조건식에서 포착된 신호와 AI 진입 판단을 확인합니다." />

      <SignalFilters
        conditions={conditions}
        defaultValues={{
          startDate: params.startDate,
          endDate: params.endDate,
          conditionId: params.conditionId,
          aiAction: params.aiAction,
          stockCode: params.stockCode,
        }}
      />

      <div className="rounded-xl border border-slate-700 bg-slate-800/50">
        {rows.length === 0 ? (
          <EmptyState message="포착된 신호가 없습니다." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-700 text-left text-xs text-slate-400">
                  <th className="px-4 py-3 font-medium">시각</th>
                  <th className="px-4 py-3 font-medium">종목</th>
                  <th className="px-4 py-3 font-medium">조건식</th>
                  <th className="px-4 py-3 font-medium text-right">신호가</th>
                  <th className="px-4 py-3 font-medium text-right">등락률</th>
                  <th className="px-4 py-3 font-medium text-right">거래량</th>
                  <th className="px-4 py-3 font-medium">AI</th>
                  <th className="px-4 py-3 font-medium">AI 요약</th>
                  <th className="px-4 py-3 font-medium text-right">응답(ms)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => {
                  const changePct = s.signal_change_pct === null ? null : Number(s.signal_change_pct);
                  return (
                    <tr key={s.id} className="border-b border-slate-700/60 last:border-0 hover:bg-slate-700/40">
                      <td className="px-4 py-3 text-xs text-slate-400">{formatTime(s.signal_time)}</td>
                      <td className="px-4 py-3">
                        <span className="text-slate-200">{s.stock_name ?? s.stock_code}</span>
                        <span className="ml-1 text-xs text-slate-500">{s.stock_code}</span>
                      </td>
                      <td className="px-4 py-3 text-slate-300">{s.condition_name ?? "-"}</td>
                      <td className="px-4 py-3 text-right text-slate-200">
                        {s.signal_price?.toLocaleString("ko-KR") ?? "-"}
                      </td>
                      <td
                        className={`px-4 py-3 text-right ${
                          changePct === null
                            ? "text-slate-400"
                            : changePct > 0
                              ? "text-emerald-400"
                              : changePct < 0
                                ? "text-red-400"
                                : "text-slate-400"
                        }`}
                      >
                        {changePct === null ? "-" : `${changePct > 0 ? "+" : ""}${changePct.toFixed(2)}%`}
                      </td>
                      <td className="px-4 py-3 text-right text-slate-400">
                        {s.volume === null ? "-" : Number(s.volume).toLocaleString("ko-KR")}
                      </td>
                      <td className="px-4 py-3">
                        <ActionBadge action={s.ai_action} />
                      </td>
                      <td
                        className="px-4 py-3 max-w-xs truncate text-xs text-slate-400"
                        title={s.ai_summary ?? undefined}
                      >
                        {s.ai_summary ?? "-"}
                      </td>
                      <td className="px-4 py-3 text-right text-xs text-slate-500">
                        {s.ai_latency_ms === null ? "-" : s.ai_latency_ms.toLocaleString("ko-KR")}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <Pagination
          page={page}
          pageSize={PAGE_SIZE}
          totalCount={totalCount}
          basePath="/signals"
          searchParams={{
            startDate: params.startDate,
            endDate: params.endDate,
            conditionId: params.conditionId,
            aiAction: params.aiAction,
            stockCode: params.stockCode,
          }}
        />
      </div>
    </div>
  );
}
