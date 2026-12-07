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

1. Import the GitHub repo in Vercel.
2. Set **Root Directory** to `web`. The Next.js preset and default build command work as they are.
3. Each push to `main` redeploys. To publish new data, rerun the pipeline, then commit `web/data/site.json`.

## Layout

- `app/`: pages (home, `market/[slug]`, `food`, `food/[slug]`, `method`)
- `components/`: price stripe, level bar, map, price chart, market detail
- `lib/data.ts`: types and loaders for `site.json` (server only)
