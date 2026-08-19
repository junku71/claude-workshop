"use client";

import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

export default function TradeRow({ id, children }: { id: string; children: ReactNode }) {
  const router = useRouter();

  return (
    <tr
      onClick={() => router.push(`/trades/${id}`)}
      className="border-b border-slate-700/50 hover:bg-slate-700/30 cursor-pointer"
    >
      {children}
    </tr>
  );
}
