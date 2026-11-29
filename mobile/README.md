# LEO household app (Android, Expo)

The household side of LEO: power status, alerts, offers, earnings and usage for one home, replayed over a recorded day. It reads the household API (`contracts/api_household.md`).

## Run it on your phone

1. Start the LEO stack (repo root): `docker compose up -d`. The API must answer on port 8030.
2. Install **Expo Go** from the Play Store. The phone and laptop must be on the same Wi-Fi.
3. Start the dev server. It needs Node 22.13 or newer (`.nvmrc`):
   ```bash
   cd mobile
   nvm use          # Node 22
   npm ci           # first time only
   npx expo start
   ```
4. Scan the QR code with Expo Go. The app finds the API on the same laptop (`http://<laptop-ip>:8030`).

If the phone can't reach the server (Expo Go says "Something went wrong" and the terminal never prints `Android Bundled`):
- campus and office Wi-Fi often stops devices from reaching each other. Turn on the phone's hotspot, connect the laptop to it, and restart `npx expo start`;
- check that the phone and laptop are on the same network;
- check that the laptop's firewall allows ports 8081 (Metro) and 8030 (API);
- or set the address in the app under **More → Settings → Server address**.

For a deployed API, set `EXPO_PUBLIC_API_URL` before `npx expo start`.

## Using the demo

- **Pick a household:** a power-saving participant, a solar home, a pump home, an AC home, or a critical premise (kept on backup in an outage).
- **Choose a recorded day and a moment** with the blue replay bar on each screen, for example "Scheduled power cut" at "Evening, 7:50 pm". Every screen then shows what that home knew at that moment.
- **Language** (English / ಕನ್ನಡ) and **large text** are in Settings.

## Layout

```
src/app/            screens (Expo Router): (tabs)/ Home, Alerts, Offers, Earnings, More; picker, settings, usage, consent
src/api/            types.ts (from the C-3 contract), client.ts (requests + offline cache)
src/components/ui.tsx  shared building blocks
src/state.tsx       household, replay run/moment, language, text size (saved on the phone)
src/replay.ts       replay moments and IST formatting
src/i18n.ts         English and Kannada UI strings (Kannada needs native-speaker review)
```

Checks: `npx tsc --noEmit` and `npx expo lint` (also run in CI).
