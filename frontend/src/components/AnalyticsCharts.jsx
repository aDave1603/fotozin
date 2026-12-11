export function formatBytes(bytes) {
  if (!bytes) return "0 MB";
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export function MetricCard({ label, value, detail, accent = "indigo" }) {
  const accents = {
    indigo: "text-indigo-300",
    emerald: "text-emerald-300",
    amber: "text-amber-300",
    rose: "text-rose-300",
  };
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <p className="text-sm text-slate-400">{label}</p>
      <p className={`mt-3 text-2xl font-bold ${accents[accent] || accents.indigo}`}>
        {value}
      </p>
      {detail && <p className="mt-1 text-xs text-slate-500">{detail}</p>}
    </div>
  );
}

export function BarChart({ title, rows, valueKey = "count", labelKey = "period", maxBars = 12, valueFormatter }) {
  const visible = rows?.slice(-maxBars) || [];
  const max = Math.max(...visible.map((row) => Number(row[valueKey] || 0)), 1);
  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <h2 className="text-sm font-semibold text-white">{title}</h2>
      {!visible.length ? (
        <div className="mt-5 rounded-xl border border-dashed border-slate-800 py-10 text-center text-sm text-slate-500">
          No analytics activity in this range
        </div>
      ) : (
        <div className="mt-5 flex h-44 items-end gap-2">
          {visible.map((row, index) => {
            const value = Number(row[valueKey] || 0);
            return (
              <div key={`${row[labelKey]}-${index}`} className="flex h-full min-w-0 flex-1 flex-col justify-end">
                <div
                  className="mx-auto w-full max-w-8 rounded-t-md bg-indigo-500/70 transition-all hover:bg-indigo-400"
                  style={{ height: `${Math.max((value / max) * 100, value ? 8 : 2)}%` }}
                  title={`${row[labelKey]}: ${valueFormatter ? valueFormatter(value) : value}`}
                />
                <span className="mt-2 truncate text-center text-[10px] text-slate-500">
                  {String(row[labelKey]).slice(5, 10) || row[labelKey]}
                </span>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

export function DistributionChart({ title, rows, labelKey, valueKey = "count" }) {
  const total = rows.reduce((sum, row) => sum + Number(row[valueKey] || 0), 0);
  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <h2 className="text-sm font-semibold text-white">{title}</h2>
      {!total ? (
        <p className="mt-5 text-sm text-slate-500">No data available</p>
      ) : (
        <div className="mt-5 space-y-3">
          {rows.map((row) => {
            const value = Number(row[valueKey] || 0);
            const percent = total ? (value / total) * 100 : 0;
            return (
              <div key={row[labelKey]}>
                <div className="mb-1 flex justify-between text-xs text-slate-400">
                  <span className="capitalize">{row[labelKey] || "Unknown"}</span>
                  <span>{value}</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                  <div className="h-full rounded-full bg-violet-500" style={{ width: `${percent}%` }} />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
