import { saveContact, SITE_URL, verify } from "@/lib/mail";

/** Step 2: the link in the confirmation email. Saves the subscriber with their choices. */
export async function GET(req: Request) {
  const p = verify(new URL(req.url).searchParams.get("t"));
  if (!p || p.p !== "confirm") return Response.redirect(`${SITE_URL}/alerts/expired`, 303);
  try {
    await saveContact(p.e, p.m, p.f);
  } catch (e) {
    console.error("confirm", e);
    return new Response("We couldn't save your alerts just now. Open the link again in a few minutes.", { status: 502 });
  }
  return Response.redirect(`${SITE_URL}/alerts/confirmed`, 303);
}
