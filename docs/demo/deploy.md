# Deploying the demo: Vercel frontend, laptop API behind a Cloudflare tunnel

The frontend is a static site on Vercel (public HTTPS, installable to a phone's home screen). The
FastAPI API, Postgres and Redis stay on Kahaan's laptop (Docker Compose); a Cloudflare tunnel gives
the API a public HTTPS address. Nothing here changes the code: it is settings in three places.

Do this after the P11 branch is merged, and finish at least a day before the 23 Dec rehearsal.
The laptop and the tunnel must be on during the demo. If they are off, the landing page still
works and "See it work" says the live demo is offline.

## 1. The one value that matters: `VITE_API_BASE`

In development the frontend calls `/api/...` and Vite's proxy strips `/api` before forwarding to
`localhost:8000` (`frontend/vite.config.ts`, the `rewrite`). The API itself has no `/api` prefix
(`/health`, `/cases/42`, `/cases/42/events` ...). So on Vercel:

- `VITE_API_BASE` = the tunnel's **bare origin**, e.g. `https://abc-def.trycloudflare.com`
- **No `/api` on the end** (the API would 404) and **no trailing slash** (the client drops one
  defensively, but set it clean).
- It is read at build time: change it, then redeploy.

## 2. Tunnel (on the laptop)

Install `cloudflared`, start the stack (`docker compose up -d`), then one of:

- **Quick tunnel** (no account or domain; the address changes each time it starts). Cloudflare
  offers these for testing, with no uptime guarantee, and a new address means a new
  `VITE_API_BASE` and a Vercel rebuild. Use it for a trial run only:
  `cloudflared tunnel --url http://localhost:8000`. It prints a `https://....trycloudflare.com`
  address. Anything that depends on it (steps 3 and 4) must be redone if it changes, so start it
  once and leave it running through the rehearsal and the demo.
- **Named tunnel (recommended for the 24 Dec demo)** (a stable address, needs a domain on Cloudflare): `cloudflared tunnel login`,
  `cloudflared tunnel create fraudlens`, route a hostname to it, and run it with ingress
  `service: http://localhost:8000`.

Check: `curl https://<tunnel>/health` returns `{"status":"ok",...}`.

The live trace uses Server-Sent Events. Cloudflare passes them through; do not put anything that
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
curl -i -X OPTIONS https://<tunnel>/health -H "Origin: https://your-app.vercel.app" -H "Access-Control-Request-Method: GET"
```

The answer must carry `access-control-allow-origin: https://your-app.vercel.app`.

## 4. Vercel project

Import the repo, set **Root Directory** to `frontend/`. Framework preset Vite (build `npm run build`,
output `dist`); `frontend/vercel.json` rewrites every path that is not a file to `/index.html`
so `/cases/42` and `/about` work on refresh. Environment variables (Production):

| Name | Value |
|---|---|
| `VITE_API_BASE` | the tunnel origin from step 1 |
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
5. Stop the tunnel: reload the landing page (still works) and press "See it work" (says the demo is
   offline). Start the tunnel again.

## If something fails

| Symptom | Likely cause |
|---|---|
| Every request fails with a CORS error in the console | Origin missing from `FRAUDLENS_CORS_ORIGINS` (scheme and host must match exactly, e.g. `https`, no `www.` mismatch), or API not restarted |
| API calls 404 | `VITE_API_BASE` ends in `/api`; remove it and redeploy |
| Calls still go to `/api/...` on the Vercel host | `VITE_API_BASE` unset at build time; set it and redeploy |
| A request fails with "Failed to fetch" rather than an error message | The tunnel or API is down, or the origin is not allowed. (Unhandled API errors now come back as a JSON 500 with CORS headers, shown as "500: Internal server error"; the API log has the traceback.) |
| Landing says online but case pages fail | `/health` answers ok even when the database is down. Before the demo, `curl https://<tunnel>/cases` or sign in and open a case |
| Trace never streams | Tunnel dropped, or token expired (sign in again) |
| "See it work" says offline though the laptop is up | The tunnel address changed since the build; update `VITE_API_BASE`, `FRAUDLENS_CORS_ORIGINS`, redeploy |
