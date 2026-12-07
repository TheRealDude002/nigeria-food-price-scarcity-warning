import { site } from "@/lib/data";
import { confirmMail, confirmToken, sendOne, SITE_URL, type Choice } from "@/lib/mail";

const EMAIL = /^[^\s@<>(),;:"]+@[^\s@<>(),;:"]+\.[a-z]{2,}$/i;
const PLACES = new Set(site.places.map((p) => p.slug));
const FOODS = new Set(site.places.flatMap((p) => p.series.map((s) => s.food)));

function choice(v: unknown, known: Set<string>): Choice | null {
  if (v === "all") return "all";
  if (!Array.isArray(v) || v.length === 0 || v.length > 200) return null;
  const ok = [...new Set(v.filter((x): x is string => typeof x === "string" && known.has(x)))];
  return ok.length ? ok : null;
}

/** Step 1: send a confirmation link. Nothing is stored until it's clicked. */
export async function POST(req: Request) {
  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return Response.json({ error: "Send the form as JSON." }, { status: 400 });
  }
  if (body.website) return Response.json({ ok: true });   // hidden field only bots fill in
  const email = typeof body.email === "string" ? body.email.trim().toLowerCase() : "";
  if (!EMAIL.test(email) || email.length > 254) {
    return Response.json({ error: "That email address doesn't look right." }, { status: 400 });
  }
  const markets = choice(body.markets, PLACES), foods = choice(body.foods, FOODS);
  if (!markets || !foods) {
    return Response.json({ error: "Pick at least one place and one food, or choose all." }, { status: 400 });
  }
  try {
    const url = `${SITE_URL}/api/confirm?t=${confirmToken(email, markets, foods)}`;
    await sendOne(confirmMail(email, url));
  } catch (e) {
    console.error("subscribe", e);
    return Response.json({ error: "We couldn't send the email just now. Try again in a few minutes." }, { status: 502 });
  }
  return Response.json({ ok: true });
}
