export const humanize = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export const bytes = (n: number) =>
  n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;

export const pct = (x: number | undefined | null, digits = 0) =>
  x === undefined || x === null ? "n/a" : `${(x * 100).toFixed(digits)}%`;

export const date = (d: string | null) =>
  d ? new Date(d + (d.length === 10 ? "T00:00:00" : "")).toLocaleDateString("en-GB", { year: "numeric", month: "short", day: "numeric" }) : "No date";

export const pageLabel = (c: { page_start: number; page_end: number; file_format: string }) =>
  c.file_format === "docx" ? "DOCX (no fixed pages)" : c.page_start === c.page_end ? `Page ${c.page_start}` : `Pages ${c.page_start}-${c.page_end}`;
