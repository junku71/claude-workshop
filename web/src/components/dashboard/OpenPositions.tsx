import EmptyState from "@/components/ui/EmptyState";
import type { OpenPosition } from "@/queries/dashboard";

export default function OpenPositions({ positions }: { positions: OpenPosition[] }) {
  return (
    <div className="rounded-xl border border-slate-700 bg-slate-800/50 p-4">
      <h2 className="mb-3 text-sm font-semibold text-slate-300">
        보유 종목 <span className="text-blue-400">{positions.length}</span>
      </h2>
      {positions.length === 0 ? (
        <EmptyState message="보유 중인 종목이 없습니다." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-700 text-left text-xs text-slate-500">
                <th className="py-2 font-medium">종목</th>
                <th className="py-2 text-right font-medium">매입가</th>
                <th className="py-2 text-right font-medium">현재가</th>
                <th className="py-2 text-right font-medium">수익률</th>
                <th className="py-2 text-right font-medium">수량</th>
              </tr>
            </thead>
            <tbody>
              {positions.map((p) => (
                <tr key={p.id} className="border-b border-slate-700/50 hover:bg-slate-700/30">
                  <td className="py-2.5">
                    <p className="text-slate-200">{p.stock_name ?? p.stock_code}</p>
                    <p className="text-xs text-slate-500">{p.stock_code}</p>
                  </td>
                  <td className="py-2.5 text-right text-slate-300">
                    {p.entry_price.toLocaleString("ko-KR")}원
                  </td>
                  <td className="py-2.5 text-right text-slate-500">-</td>
                  <td className="py-2.5 text-right text-slate-500">-</td>
                  <td className="py-2.5 text-right text-slate-300">
                    {p.quantity.toLocaleString("ko-KR")}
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
