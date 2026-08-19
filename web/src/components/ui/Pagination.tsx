import Link from "next/link";

type PaginationProps = {
  page: number;
  pageSize: number;
  totalCount: number;
  basePath: string;
  searchParams?: Record<string, string | undefined>;
};

export default function Pagination({ page, pageSize, totalCount, basePath, searchParams }: PaginationProps) {
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));
  const start = totalCount === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, totalCount);

  const hrefFor = (p: number) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(searchParams ?? {})) {
      if (value) query.set(key, value);
    }
    query.set("page", String(p));
    return `${basePath}?${query.toString()}`;
  };

  return (
    <div className="flex items-center justify-between border-t border-slate-700 px-4 py-3">
      <p className="text-sm text-slate-400">
        전체 {totalCount.toLocaleString("ko-KR")}건 중 {start}-{end}건
      </p>
      <div className="flex items-center gap-2">
        {page <= 1 ? (
          <button disabled className="rounded bg-slate-700 px-3 py-1 text-sm opacity-30">이전</button>
        ) : (
          <Link href={hrefFor(page - 1)} className="rounded bg-slate-700 px-3 py-1 text-sm hover:bg-slate-600">이전</Link>
        )}
        <span className="text-sm text-slate-400 px-1">{page} / {totalPages}</span>
        {page >= totalPages ? (
          <button disabled className="rounded bg-slate-700 px-3 py-1 text-sm opacity-30">다음</button>
        ) : (
          <Link href={hrefFor(page + 1)} className="rounded bg-slate-700 px-3 py-1 text-sm hover:bg-slate-600">다음</Link>
        )}
      </div>
    </div>
  );
}
