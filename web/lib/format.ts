const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
  "October", "November", "December"];

export function month(m: string, long = false): string {
  const [y, mm] = m.split("-").map(Number);
  return `${(long ? MONTHS_LONG : MONTHS)[mm - 1]} ${y}`;
}

export function monthName(m: string): string {
  return MONTHS_LONG[Number(m.split("-")[1]) - 1];
}

export function naira(n: number | null | undefined): string {
  if (n == null) return "–";
  return "₦" + Math.round(n).toLocaleString("en-NG");
}

export function gapText(gap: number | null | undefined): string {
  if (gap == null) return "";
  const pct = Math.round(gap * 100);
  if (Math.abs(pct) < 3) return "close to its usual price";
  return pct > 0 ? `${pct}% above usual` : `${-pct}% below usual`;
}

export function unitText(u: string | null | undefined): string {
  if (!u) return "";
  const s = u.trim();
  if (/^unit$/i.test(s) || /^ea$/i.test(s)) return "each";
  if (/^l$/i.test(s)) return "per litre";
  if (/^kg$/i.test(s)) return "per kg";
  return "per " + s.toLowerCase().replace(/\s+/g, " ");
}
