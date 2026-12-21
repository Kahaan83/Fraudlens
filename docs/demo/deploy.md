# Deploying the demo: Vercel frontend, laptop API behind Tailscale Funnel

The frontend is a static site on Vercel (public HTTPS, installable to a phone's home screen). The
FastAPI API, Postgres and Redis stay on Kahaan's laptop (Docker Compose); Tailscale Funnel gives
the API a fixed public HTTPS address. Nothing here changes the code: it is settings in three places.

The laptop must be on, with Docker running, during the demo. No terminal window has to stay open:
Funnel runs in the background and comes back by itself after a reboot. If the laptop is off, the
landing page, `/about` and `/login` still load and "Open the live app" says the live demo is offline.

**Live now (set up 21 Dec):** site `https://fraudlens-isp.vercel.app` (Vercel project `fraudlens`; the old
`https://isp-2026-inky.vercel.app` still serves the same build, for printed QR codes and slides), API
`https://kahaan.tail30c484.ts.net`. Both addresses are fixed, so steps 2 to 4 are done once.

## 1. The one value that matters: `VITE_API_BASE`

In development the frontend calls `/api/...` and Vite's proxy strips `/api` before forwarding to
`localhost:8000` (`frontend/vite.config.ts`, the `rewrite`). The API itself has no `/api` prefix
(`/health`, `/cases/42`, `/cases/42/events` ...). So on Vercel:

- `VITE_API_BASE` = the Funnel's **bare origin**, e.g. `https://<machine>.<tailnet>.ts.net`
- **No `/api` on the end** (the API would 404) and **no trailing slash** (the client drops one
  defensively, but set it clean).
- It is read at build time: change it, then redeploy.

## 2. Public address: Tailscale Funnel (on the laptop)

Why Funnel: it gives a fixed `*.ts.net` address for free with no domain. A Cloudflare quick tunnel
gets a new address on every restart, and each new address means a new `VITE_API_BASE` and a Vercel
redeploy. A Cloudflare named tunnel is fixed, but it needs a domain on Cloudflare.

Start the stack (`docker compose up -d`), then, once (in PowerShell):

1. Install and sign in: `winget install Tailscale.Tailscale`, then
   `& 'C:\Program Files\Tailscale\tailscale.exe' up` and open the login link it prints.
2. Run `tailscale up --unattended`. On Windows the service otherwise idles unless the tray app is
   open, and every command answers `unexpected state: NoState`. Unattended mode also keeps Funnel
   up after a reboot or sign-out.
3. Run `tailscale funnel --bg 8000`. The first time, it prints a link to enable Funnel for the
   tailnet: open it, enable, and the command finishes and prints
   `https://<machine>.<tailnet>.ts.net/ |-- proxy http://127.0.0.1:8000`. `--bg` saves the setting,
   so it does not have to be run again.

Check: `curl https://<machine>.<tailnet>.ts.net/health` returns `{"status":"ok",...}`. A brand-new
Funnel address can take a few minutes to resolve on other networks (a phone on mobile data said
"offline" at first, then worked).

To see the setting: `tailscale funnel status`. To turn it off after the demo:
`tailscale funnel --https=443 off`.

The live trace uses Server-Sent Events. Funnel passes them through; do not put anything that
buffers responses in front.

## 3. CORS on the API

The browser sends the Vercel origin, so the API must allow it. Put this in the repo-root `.env`
on the laptop (never committed); `docker-compose.yml`'s shared `x-app` block loads it into the api
container through `env_file`. It is a JSON list, origins only (scheme + host, no path; a trailing
slash or stray spaces are stripped by the API); `https://your-app.vercel.app` is a placeholder for your production address:

```
FRAUDLENS_CORS_ORIGINS=["https://your-app.vercel.app"]
```

Add a custom domain or `http://localhost:5173` to the list if used. Then
`docker compose up -d --force-recreate api` picks it up.

Only the production Vercel origin is listed. Vercel preview URLs (`*-git-*.vercel.app` and the
like) will get CORS errors, and the landing page will show the demo as offline. Test on the
production URL, or add the preview origin to the JSON list and restart the api. Check from the laptop:

```
curl -i -X OPTIONS https://<machine>.<tailnet>.ts.net/health -H "Origin: https://your-app.vercel.app" -H "Access-Control-Request-Method: GET"
```

The answer must carry `access-control-allow-origin: https://your-app.vercel.app`.

## 4. Vercel project

Import the repo, set **Root Directory** to `frontend/`. Framework preset Vite (build `npm run build`,
output `dist`); `frontend/vercel.json` rewrites every path that is not a file to `/index.html`
so `/cases/42` and `/about` work on refresh. Environment variables (Production):

| Name | Value |
|---|---|
| `VITE_API_BASE` | the Funnel origin from step 2 (see step 1 for the format) |
| `VITE_SUPABASE_URL` | the Supabase project URL (same as `frontend/.env`) |
| `VITE_SUPABASE_ANON_KEY` | the Supabase anon key (the public one, never the service key) |

Deploy. Put the resulting address in `FRAUDLENS_CORS_ORIGINS` (step 3) if you did not know it
before.

## 5. Auth: nothing changes

The API verifies the Supabase JWT against the project's JWKS, and the sign-in is email and
password, so no redirect URL or site URL needs adding in Supabase. The live trace sends the token as
`?access_token=` (an `EventSource` cannot set headers); the API already redacts it from its logs.

## 6. Check on a phone (Task 11.7 Step 6)

From the Vercel address on a real phone:

1. The landing page plays or shows its stills.
2. Add to Home Screen (iOS: Share, then Add to Home Screen; Android Chrome: menu, Install app). It
   opens full screen with the dark blue bar and the lens icon.
3. Sign in as the reviewer, sign off an STR.
4. Start an investigation on the laptop: the trace streams in the laptop's browser at the Vercel address. (The phone's case view hides the evidence tabs, so the trace is not shown there.)
5. Turn Funnel off (`tailscale funnel --https=443 off`): reload the landing page (still works) and
   press "Open the live app" (says the demo is offline). Turn it on again with `tailscale funnel --bg 8000`.

## If something fails

| Symptom | Likely cause |
|---|---|
| Every request fails with a CORS error in the console | Origin missing from `FRAUDLENS_CORS_ORIGINS` (scheme and host must match exactly, e.g. `https`, no `www.` mismatch), or API not restarted |
| API calls 404 | `VITE_API_BASE` ends in `/api`; remove it and redeploy |
| Calls still go to `/api/...` on the Vercel host | `VITE_API_BASE` unset at build time; set it and redeploy |
| A request fails with "Failed to fetch" rather than an error message | Funnel or the API is down, or the origin is not allowed. (Unhandled API errors now come back as a JSON 500 with CORS headers, shown as "500: Internal server error"; the API log has the traceback.) |
| Landing says online but case pages fail | `/health` answers ok even when the database is down. Before the demo, `curl https://<machine>.<tailnet>.ts.net/cases` or sign in and open a case |
| Trace never streams | Funnel or Tailscale off (`tailscale funnel status`), or token expired (sign in again) |
| "Open the live app" says offline though the laptop is up | Run `tailscale funnel status`, then `curl` the `/health` address from the laptop. A new Funnel address can take a few minutes to resolve. Check `VITE_API_BASE` in the built site matches the Funnel address |
| Any `tailscale` command says `unexpected state: NoState` | Tailscale is idle: run `tailscale up --unattended` (Windows) |
| `curl` works from the laptop but the site says offline | Make sure the api container runs code with the CORS setting (master since P11) and `.env` lists the Vercel origin; `docker compose up -d --force-recreate api` |
