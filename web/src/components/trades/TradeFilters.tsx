"use client";

import { useRouter, useSearchParams } from "next/navigation";
import type { FormEvent } from "react";

export type ConditionOption = {
  id: number;
  name: string;
};

const EXIT_REASON_OPTIONS = [
  { value: "", label: "전체" },
  { value: "TARGET", label: "목표가" },
  { value: "STOP_LOSS", label: "손절" },
  { value: "TRAILING_STOP", label: "트레일링" },
  { value: "TIME_LIMIT", label: "시간초과" },
];

const INPUT_CLASS =
  "rounded bg-slate-800 border border-slate-600 px-3 py-1.5 text-sm text-slate-200 focus:border-blue-500 focus:outline-none";
const LABEL_CLASS = "flex flex-col gap-1 text-xs text-slate-400";
const FILTER_KEYS = ["dateFrom", "dateTo", "conditionId", "stockCode", "exitReason"] as const;

export default function TradeFilters({ conditions }: { conditions: ConditionOption[] }) {
  const router = useRouter();
  const searchParams = useSearchParams();

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const params = new URLSearchParams();

    for (const key of FILTER_KEYS) {
      const value = (formData.get(key) as string | null)?.trim();
      if (value) params.set(key, value);
    }

    router.push(`/trades?${params.toString()}`);
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-wrap items-end gap-3 mb-4">
      <label className={LABEL_CLASS}>
        시작일
        <input type="date" name="dateFrom" defaultValue={searchParams.get("dateFrom") ?? ""} className={INPUT_CLASS} />
      </label>
      <label className={LABEL_CLASS}>
        종료일
        <input type="date" name="dateTo" defaultValue={searchParams.get("dateTo") ?? ""} className={INPUT_CLASS} />
      </label>
      <label className={LABEL_CLASS}>
        조건식
        <select name="conditionId" defaultValue={searchParams.get("conditionId") ?? ""} className={INPUT_CLASS}>
          <option value="">전체</option>
          {conditions.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <label className={LABEL_CLASS}>
        종목코드
        <input
          type="text"
          name="stockCode"
          placeholder="005930"
          defaultValue={searchParams.get("stockCode") ?? ""}
          className={INPUT_CLASS}
        />
      </label>
      <label className={LABEL_CLASS}>
        청산사유
        <select name="exitReason" defaultValue={searchParams.get("exitReason") ?? ""} className={INPUT_CLASS}>
          {EXIT_REASON_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" className="rounded bg-blue-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-500">
        조회
      </button>
    </form>
  );
}
