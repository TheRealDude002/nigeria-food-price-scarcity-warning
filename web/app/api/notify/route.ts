import alerts from "@/data/alerts.json";
import { alertMail, contactProperties, dec, listContacts, markSent, matches, sendBatch, type Alerts } from "@/lib/mail";

/** Weekly (Vercel cron, Mondays after the data refresh): email each subscriber the new early
 *  warnings for their places and foods. Each contact is marked with the alerts id it was handled
 *  for, so a rerun, or a week with no new data, sends nothing twice. */
export async function GET(req: Request) {
  const secret = process.env.CRON_SECRET;
  if (!secret || req.headers.get("authorization") !== `Bearer ${secret}`) {
    return new Response("Not allowed", { status: 401 });
  }
  const a = alerts as Alerts;
  const contacts = (await listContacts()).filter((c) => !c.unsubscribed);
  let sent = 0, skipped = 0;
  const due: { email: string; mail: ReturnType<typeof alertMail> | null }[] = [];
  for (const c of contacts) {
    const props = await contactProperties(c);
    if (props.last_sent === a.id) { skipped++; continue; }
    const mine = a.new.filter((w) => matches(w, dec(props.markets), dec(props.foods)));
    due.push({ email: c.email, mail: mine.length ? alertMail(c.email, mine) : null });
  }
  const mails = due.flatMap((d) => (d.mail ? [d.mail] : []));
  await sendBatch(mails);
  sent = mails.length;
  for (const d of due) await markSent(d.email, a.id);
  const summary = { alerts: a.id, new: a.new.length, subscribers: contacts.length, sent, alreadyDone: skipped };
  console.log("notify", summary);
  return Response.json(summary);
}
