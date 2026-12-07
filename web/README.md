# Dashboard (Next.js)

A static, mobile-first site built from one data file, `data/site.json`, which the Python
pipeline writes (`python -m fpw.site`, run from the project root). Every page is prebuilt
at deploy time, so nothing runs on a server.

## Run locally

```
npm install
npm run dev      # http://localhost:3000
npm run build    # production build
```

## Deploy on Vercel

The Vercel project `nigeria-food-price-warning` is connected to this repo with **Root Directory** `web`
and the Next.js preset, so each push to `main` redeploys. New data arrives from the weekly GitHub Actions
refresh, which commits `web/data/site.json` (see the main README).

## Layout

- `app/`: pages (home, `market/[slug]`, `food`, `food/[slug]`, `method`, `alerts`) and `api/` (subscribe, confirm, unsubscribe, notify)
- `components/`: price stripe, level bar, map, price chart, market detail
- `lib/data.ts`: types and loaders for `site.json` (server only)
- `lib/mail.ts`: email alerts: signed links, Resend contacts and sending, email content
- `vercel.json`: the Monday cron that sends alerts
