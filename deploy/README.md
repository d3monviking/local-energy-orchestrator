# Deploying LEO (free tiers)

The deployed version serves the recorded runs only. The shared replay clock,
the gateway, MQTT and the device mocks stay on the local stack.

| Piece | Host | Config |
|---|---|---|
| Database | Neon (free) | the `leo` database, copied with `deploy/push_db.sh` |
| Cloud API | Render (free web service) | `render.yaml` |
| Operator and DISCOM consoles | Vercel (Hobby) | root directory `web` |
| Household app | EAS Build (free) | `mobile/eas.json`, profile `preview` |

## Once

1. **Neon**: create a project (region: Singapore), copy the connection string
   (with `?sslmode=require`), then run
   `NEON_URL='…' deploy/push_db.sh`.
2. **Render**: New → Blueprint → this repo. Paste the Neon string as
   `DATABASE_URL`. Check `https://<api>.onrender.com/api/runs`.
3. **Vercel**: New Project → this repo, root directory `web`, environment:
   - `NEXT_PUBLIC_CLOUD_API_URL` = the Render URL
   - `NEXT_PUBLIC_SHARED_REPLAY` = `0`
   - `NEXT_PUBLIC_READ_ONLY` = `1` (every action stays in the browser; a refresh resets it)
4. **APK**: in `mobile/`, set `EXPO_PUBLIC_API_URL` in `eas.json`
   (profile `preview`) to the Render URL, then
   `npx eas-cli@latest build -p android --profile preview`.
   `EXPO_PUBLIC_READ_ONLY=1` is already set there: replies, consent and
   enrolment stay on the phone until the app restarts.

## After re-recording

`NEON_URL='…' deploy/push_db.sh`. Nothing else: the API, consoles and APK
read the new recordings straight away.

Code changes: a push to `main` redeploys Render and Vercel; the app needs a
new APK.

Note: the free API sleeps after 15 minutes idle; open it a minute before a demo.
