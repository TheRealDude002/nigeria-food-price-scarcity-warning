import "server-only";
import { createHmac, timingSafeEqual } from "node:crypto";
import { month, naira, unitText } from "@/lib/format";

/* Email alerts. Subscribers live in Resend as contacts (no database of our own):
 *   unsubscribed  Resend's own flag
 *   markets       "all" or comma-separated place slugs
 *   foods         "all" or comma-separated food slugs
 *   last_sent     id of the last alerts.json this contact was processed for (stops repeats)
 * Nobody is stored until they click the confirmation link, which carries their choices, signed.
 */

export const SITE_URL = process.env.SITE_URL ?? "https://foodalerts.byclaystudio.com";
const FROM = process.env.ALERTS_FROM ?? "Nigeria food price alerts <alerts@byclaystudio.com>";
const API = process.env.RESEND_API_BASE ?? "https://api.resend.com";
const CONFIRM_DAYS = 3;

export type Warning = {
  place: string; placeName: string; state: string | null; level: string; food: string; foodLabel: string;
  item: string; unit: string | null; price: number | null; last: string; phase: string;
  month: string; high: number | null; likely: number | null;
};
export type Alerts = { id: string; flagged: string[]; new: Warning[] };
export type Choice = "all" | string[];

// --- signed tokens -----------------------------------------------------------------------
type Payload = { p: "confirm"; e: string; m: Choice; f: Choice; x: number } | { p: "unsub"; e: string };

function secret(): string {
  const s = process.env.ALERTS_SECRET;
  if (!s || s.length < 32) throw new Error("ALERTS_SECRET is not set");
  return s;
}

const b64 = (b: Buffer | string) => Buffer.from(b).toString("base64url");
const mac = (body: string) => createHmac("sha256", secret()).update(body).digest();

export function sign(p: Payload): string {
  const body = b64(JSON.stringify(p));
  return `${body}.${b64(mac(body))}`;
}

export function verify(token: string | null): Payload | null {
  if (!token) return null;
  const [body, sig] = token.split(".");
  if (!body || !sig) return null;
  const want = mac(body), got = Buffer.from(sig, "base64url");
  if (got.length !== want.length || !timingSafeEqual(got, want)) return null;
  try {
    const p = JSON.parse(Buffer.from(body, "base64url").toString("utf8")) as Payload;
    if (p.p === "confirm" && p.x < Date.now()) return null;
    return p;
  } catch {
    return null;
  }
}

export const confirmToken = (e: string, m: Choice, f: Choice) =>
  sign({ p: "confirm", e, m, f, x: Date.now() + CONFIRM_DAYS * 864e5 });
export const unsubUrl = (e: string) => `${SITE_URL}/api/unsubscribe?t=${sign({ p: "unsub", e })}`;

// --- Resend ------------------------------------------------------------------------------
async function resend(path: string, method: string, body?: unknown): Promise<Response> {
  const key = process.env.RESEND_API_KEY;
  if (!key) throw new Error("RESEND_API_KEY is not set");
  for (let attempt = 0; ; attempt++) {
    const r = await fetch(`${API}${path}`, {
      method, body: body === undefined ? undefined : JSON.stringify(body),
      headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    });
    if (r.status !== 429 || attempt >= 4) return r;   // 10 requests a second per team
    await new Promise((ok) => setTimeout(ok, 1100 * (attempt + 1)));
  }
}

async function must(r: Response, what: string): Promise<Response> {
  if (!r.ok) throw new Error(`${what}: Resend ${r.status} ${(await r.text()).slice(0, 300)}`);
  return r;
}

let propsReady = false;
async function ensureProperties() {
  if (propsReady) return;
  for (const key of ["markets", "foods", "last_sent"]) {
    await resend("/contact-properties", "POST", { key, type: "string", fallback_value: "" }); // exists: ignored
  }
  propsReady = true;
}

const enc = (c: Choice) => (c === "all" ? "all" : c.join(","));
export const dec = (s: unknown): Choice => (typeof s !== "string" || s === "" || s === "all" ? "all" : s.split(","));

/** Create or update a confirmed subscriber. */
export async function saveContact(email: string, m: Choice, f: Choice) {
  await ensureProperties();
  const properties = { markets: enc(m), foods: enc(f) };
  const path = `/contacts/${encodeURIComponent(email)}`;
  const up = await resend(path, "PATCH", { unsubscribed: false, properties });
  if (up.ok) return;
  if (up.status !== 404) await must(up, "update contact");
  await must(await resend("/contacts", "POST", { email, unsubscribed: false, properties }), "create contact");
}

export async function unsubscribe(email: string) {
  const r = await resend(`/contacts/${encodeURIComponent(email)}`, "PATCH", { unsubscribed: true });
  if (!r.ok && r.status !== 404) await must(r, "unsubscribe");
}

export type Contact = { id: string; email: string; unsubscribed: boolean; properties?: Record<string, unknown> };

export async function listContacts(): Promise<Contact[]> {
  const out: Contact[] = [];
  let after = "";
  for (;;) {
    const r = await must(await resend(`/contacts?limit=100${after ? `&after=${after}` : ""}`, "GET"), "list contacts");
    const page = (await r.json()) as { data: Contact[]; has_more?: boolean };
    out.push(...page.data);
    if (!page.has_more || page.data.length === 0) return out;
    after = page.data[page.data.length - 1].id;
  }
}

export async function contactProperties(c: Contact): Promise<Record<string, unknown>> {
  if (c.properties) return c.properties;
  const r = await must(await resend(`/contacts/${c.id}`, "GET"), "get contact");
  return ((await r.json()) as Contact).properties ?? {};
}

export async function markSent(email: string, id: string) {
  await must(await resend(`/contacts/${encodeURIComponent(email)}`, "PATCH", { properties: { last_sent: id } }),
    "mark sent");
}

type Mail = { to: string; subject: string; html: string; text: string; unsub?: string };

function payload(m: Mail) {
  return {
    from: FROM, to: [m.to], subject: m.subject, html: m.html, text: m.text,
    ...(m.unsub ? { headers: { "List-Unsubscribe": `<${m.unsub}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" } } : {}),
  };
}

export async function sendOne(m: Mail) {
  await must(await resend("/emails", "POST", payload(m)), "send email");
}

export async function sendBatch(mails: Mail[]) {
  for (let i = 0; i < mails.length; i += 100) {
    await must(await resend("/emails/batch", "POST", mails.slice(i, i + 100).map(payload)), "send batch");
  }
}

// --- content -----------------------------------------------------------------------------
const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
const INK = "#1D2B53", SOFT = "#4A5675";
const wrap = (inner: string) => `<!doctype html><html><body style="margin:0;background:#F7F8F5">
<div style="max-width:560px;margin:0 auto;padding:24px 20px;font-family:Arial,Helvetica,sans-serif;color:${INK};font-size:16px;line-height:1.5">
${inner}</div></body></html>`;

export function confirmMail(email: string, url: string): Mail {
  return {
    to: email, subject: "Confirm your food price alerts",
    html: wrap(`<h1 style="font-size:22px;margin:0 0 12px">Confirm your email</h1>
<p>Click below to start getting an email when a food you picked could rise to Alert level in the next 3 months.</p>
<p style="margin:24px 0"><a href="${esc(url)}" style="background:${INK};color:#fff;padding:12px 18px;border-radius:6px;text-decoration:none;font-weight:bold">Confirm alerts</a></p>
<p style="color:${SOFT};font-size:14px">The link works for ${CONFIRM_DAYS} days. If you didn't sign up, ignore this email and nothing happens.</p>`),
    text: `Confirm your food price alerts:\n${url}\n\nThe link works for ${CONFIRM_DAYS} days. If you didn't sign up, ignore this email.`,
  };
}

const placeText = (w: Warning) => (w.level === "market" ? `${w.placeName}, ${w.state}` : w.placeName);

export function alertMail(email: string, ws: Warning[]): Mail {
  const unsub = unsubUrl(email);
  const one = ws.length === 1;
  const subject = one ? `${ws[0].foodLabel} in ${placeText(ws[0])} could reach Alert`
    : `${ws.length} food prices could reach Alert`;
  const rows = ws.map((w) => {
    const u = unitText(w.unit);
    return {
      html: `<tr><td style="padding:12px 0;border-top:1px solid #D9DEE6">
<a href="${SITE_URL}/market/${w.place}" style="color:${INK};font-weight:bold">${esc(w.item)}</a>, ${esc(placeText(w))}<br>
<span style="color:${SOFT}">Now ${naira(w.price)} ${esc(u)} (${esc(w.phase)}, ${month(w.last)}).
Could reach Alert by ${month(w.month, true)}: most likely ${naira(w.likely)}, up to ${naira(w.high)}.</span></td></tr>`,
      text: `- ${w.item}, ${placeText(w)}: now ${naira(w.price)} ${u} (${w.phase}, ${month(w.last)}). `
        + `Could reach Alert by ${month(w.month, true)}: most likely ${naira(w.likely)}, up to ${naira(w.high)}.\n  ${SITE_URL}/market/${w.place}`,
    };
  });
  const note = "This is a warning, not a certainty: about 1 in 3 of these warnings don't end in an Alert, "
    + "and sudden shocks like a road closure can't be forecast.";
  return {
    to: email, subject, unsub,
    html: wrap(`<h1 style="font-size:22px;margin:0 0 8px">${one ? "A food price" : `${ws.length} food prices`} could rise to Alert</h1>
<p style="color:${SOFT};margin:0 0 8px">New since last week. Alert means clearly above the usual price for the time of year, after inflation.</p>
<table style="width:100%;border-collapse:collapse">${rows.map((r) => r.html).join("")}</table>
<p style="color:${SOFT};font-size:14px;margin-top:20px">${note} <a href="${SITE_URL}/method" style="color:${SOFT}">How it works</a>.</p>
<p style="color:${SOFT};font-size:13px;margin-top:20px"><a href="${unsub}" style="color:${SOFT}">Unsubscribe</a> or <a href="${SITE_URL}/alerts" style="color:${SOFT}">change what you get</a>.</p>`),
    text: `New since last week: food prices that could rise to Alert in the next 3 months.\n\n${rows.map((r) => r.text).join("\n")}\n\n${note}\n\nUnsubscribe: ${unsub}\nChange what you get: ${SITE_URL}/alerts\n`,
  };
}

export function matches(w: Warning, markets: Choice, foods: Choice): boolean {
  return (markets === "all" || markets.includes(w.place)) && (foods === "all" || foods.includes(w.food));
}
