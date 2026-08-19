export function pnlColor(value: number | null | undefined): string {
  if (!value) return "text-slate-400";
  return value > 0 ? "text-emerald-400" : "text-red-400";
}

export function pnlBgColor(value: number | null | undefined): string {
  if (!value) return "bg-slate-800";
  return value > 0 ? "bg-emerald-950/50" : "bg-red-950/50";
}

export function PnlPct({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) {
    return <span className="text-slate-400">-</span>;
  }
  const sign = value > 0 ? "+" : "";
  return <span className={pnlColor(value)}>{sign}{value.toFixed(2)}%</span>;
}

export function PnlAmount({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) {
    return <span className="text-slate-400">-</span>;
  }
  const sign = value > 0 ? "+" : "";
  return <span className={pnlColor(value)}>{sign}{value.toLocaleString("ko-KR")}원</span>;
}

export function PnlCell({ pct, amount }: { pct: number | null | undefined; amount: number | null | undefined }) {
  return (
    <div className="flex flex-col">
      <span className="text-sm font-medium"><PnlPct value={pct} /></span>
      <span className="text-xs"><PnlAmount value={amount} /></span>
    </div>
  );
}
