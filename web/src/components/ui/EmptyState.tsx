export default function EmptyState({ message }: { message: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 text-slate-500">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.5} className="h-12 w-12">
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 13.5h6m-9 4.5h12a2.25 2.25 0 0 0 2.25-2.25V8.25A2.25 2.25 0 0 0 18 6h-5.379a1.5 1.5 0 0 1-1.06-.44l-1.122-1.12A1.5 1.5 0 0 0 9.38 4H6a2.25 2.25 0 0 0-2.25 2.25v9.5A2.25 2.25 0 0 0 6 18Z" />
      </svg>
      <p className="mt-3 text-sm">{message}</p>
    </div>
  );
}
