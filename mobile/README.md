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

- **First launch** shows three intro slides (forecast, earn, backup); Skip goes straight on.
- **Pick a household:** a power-saving participant, a solar home, a pump home, an AC home, or a critical premise (kept on backup in an outage).
- **Choose a recorded day and a moment** with the green replay bar on each screen, for example "Scheduled power cut" at "Evening, 7:50 pm". Every screen then shows what that home knew at that moment.
- **Act on offers:** open an offer to answer YES or NO (before its window starts), or opt out of an automatic AC or pump event (until it ends). Replies are saved against the recorded day, at the replay moment.
- **Community** (tab): the three battery blocks, what LEO has paid out, critical premises kept on backup (by category), recent events.
- **Backup** (critical premises, from Home or Profile): standby or live, the limit in amps and what is drawn, the registration.
- **Profile** (the round button top left on Home): connection details, language (English / ಕನ್ನಡ), large text, data and consent, joining a programme, Help, switching household.

## Layout

```
src/app/            screens (Expo Router)
  (tabs)/           Home, Offers, Usage, Wallet, Community
  offer/[id].tsx    one offer or automated event, with reply / opt-out
  earning/[id].tsx  one statement entry, "why this amount"
  profile, backup, help, alerts, consents, enrol, settings (replay + server)
  onboarding, picker (first launch, then the demo household)
src/api/            types.ts (from the C-3 contract), client.ts (reads with offline cache, actions)
src/components/ui.tsx  design building blocks (cards, pills, buttons, segmented control, replay bar)
src/theme.ts        design colours, fonts (Plus Jakarta Sans, JetBrains Mono), spacing
src/icons.ts        the Lucide icons used, imported one by one (keeps the bundle small)
src/offers.ts       how offers and events are shown (icon, title, status)
src/state.tsx       household, replay run/moment, language, text size (saved on the phone)
src/replay.ts       replay moments and IST formatting
src/i18n.ts         English and Kannada UI strings (Kannada needs native-speaker review)
```

Checks: `npx tsc --noEmit` and `npx expo lint` (also run in CI).
