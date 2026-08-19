export const STYLE_COLORS: Record<string, string> = {
  "매도벽 흡수": "text-blue-400",
  "분봉 구조 전환": "text-purple-400",
  "대장 재돌파": "text-amber-400",
  "선행 수급": "text-cyan-400",
  "기관 동반 돌파": "text-emerald-400",
  "갭상승 눌림 반등": "text-rose-400",
  "기본": "text-slate-400",
};

export function styleColor(style: string | null | undefined): string {
  if (!style) return STYLE_COLORS["기본"];
  return STYLE_COLORS[style] ?? STYLE_COLORS["기본"];
}
