import { SITE_URL, unsubscribe, verify } from "@/lib/mail";

async function handle(req: Request): Promise<string | null> {
  const p = verify(new URL(req.url).searchParams.get("t"));
  if (!p || p.p !== "unsub") return null;
  await unsubscribe(p.e);
  return p.e;
}

/** The link in every alert email. */
export async function GET(req: Request) {
  try {
    if (!(await handle(req))) return new Response("This unsubscribe link isn't valid.", { status: 400 });
  } catch (e) {
    console.error("unsubscribe", e);
    return new Response("We couldn't unsubscribe you just now. Open the link again in a few minutes.", { status: 502 });
  }
  return Response.redirect(`${SITE_URL}/alerts/unsubscribed`, 303);
}

/** One-click unsubscribe from the mail app (List-Unsubscribe-Post). */
export async function POST(req: Request) {
  try {
    return (await handle(req)) ? new Response(null, { status: 200 }) : new Response(null, { status: 400 });
  } catch (e) {
    console.error("unsubscribe", e);
    return new Response(null, { status: 502 });
  }
}
