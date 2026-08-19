const EXIT_REASON_STYLES: Record<string, string> = {
  TARGET: "bg-emerald-900/60 text-emerald-300",
  STOP_LOSS: "bg-red-900/60 text-red-300",
  TRAILING_STOP: "bg-amber-900/60 text-amber-300",
  TIME_LIMIT: "bg-slate-700 text-slate-300",
};

const EXIT_REASON_LABELS: Record<string, string> = {
  TARGET: "목표가",
  STOP_LOSS: "손절",
  TRAILING_STOP: "트레일링스탑",
  TIME_LIMIT: "시간제한",
};

export function ExitReasonBadge({ reason }: { reason: string | null }) {
  if (!reason) {
    return <span className="inline-block rounded px-2 py-0.5 text-xs font-medium bg-slate-800 text-slate-500">보유중</span>;
  }
  const style = EXIT_REASON_STYLES[reason] ?? "bg-slate-700 text-slate-300";
  const label = EXIT_REASON_LABELS[reason] ?? reason;
  return <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${style}`}>{label}</span>;
}

const ACTION_STYLES: Record<string, string> = {
  BUY: "bg-emerald-900/60 text-emerald-300",
  SKIP: "bg-slate-700 text-slate-300",
};

const ACTION_LABELS: Record<string, string> = {
  BUY: "매수",
  SKIP: "스킵",
};

export function ActionBadge({ action }: { action: string | null }) {
  if (!action) {
    return <span className="inline-block rounded px-2 py-0.5 text-xs font-medium bg-slate-800 text-slate-500">대기중</span>;
  }
  const style = ACTION_STYLES[action] ?? "bg-slate-700 text-slate-300";
  const label = ACTION_LABELS[action] ?? action;
  return <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${style}`}>{label}</span>;
}
