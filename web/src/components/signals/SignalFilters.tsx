import Link from "next/link";

type SignalFiltersProps = {
  conditions: { id: number; name: string }[];
  defaultValues: {
    startDate?: string;
    endDate?: string;
    conditionId?: string;
    aiAction?: string;
    stockCode?: string;
  };
};

const fieldClass =
  "w-full rounded border border-slate-600 bg-slate-900 px-3 py-1.5 text-sm text-slate-200 focus:border-slate-400 focus:outline-none";
const labelClass = "mb-1 block text-xs font-medium text-slate-400";

export default function SignalFilters({ conditions, defaultValues }: SignalFiltersProps) {
  return (
    <form method="get" className="mb-6 rounded-lg border border-slate-700 bg-slate-800 p-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
        <div>
          <label className={labelClass}>시작일</label>
          <input type="date" name="startDate" defaultValue={defaultValues.startDate} className={fieldClass} />
        </div>
        <div>
          <label className={labelClass}>종료일</label>
          <input type="date" name="endDate" defaultValue={defaultValues.endDate} className={fieldClass} />
        </div>
        <div>
          <label className={labelClass}>조건식</label>
          <select name="conditionId" defaultValue={defaultValues.conditionId ?? ""} className={fieldClass}>
            <option value="">전체</option>
            {conditions.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className={labelClass}>AI 판단</label>
          <select name="aiAction" defaultValue={defaultValues.aiAction ?? ""} className={fieldClass}>
            <option value="">전체</option>
            <option value="BUY">BUY</option>
            <option value="SKIP">SKIP</option>
          </select>
        </div>
        <div>
          <label className={labelClass}>종목코드</label>
          <input
            type="text"
            name="stockCode"
            defaultValue={defaultValues.stockCode}
            placeholder="예: 005930"
            className={fieldClass}
          />
        </div>
      </div>
      <div className="mt-4 flex items-center gap-2">
        <button type="submit" className="rounded bg-slate-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-slate-500">
          조회
        </button>
        <Link href="/signals" className="rounded bg-slate-700 px-4 py-1.5 text-sm text-slate-300 hover:bg-slate-600">
          초기화
        </Link>
      </div>
    </form>
  );
}
