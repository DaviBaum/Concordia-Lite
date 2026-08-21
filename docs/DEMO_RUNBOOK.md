# Oma investor demo runbook

## Apply the remake

Copy the overlay files into the repository root, preserving paths. The overlay replaces only the investor experience and its documentation; the underlying optimizer and technical evidence instrument remain intact.

## Install and build

From the repository root:

```bash
uv run python scripts/export_oma_demo_data.py
cd frontend
npm ci
npm run test
npm run build
npx vite preview --host 127.0.0.1 --port 4310
```

Open:

```text
http://127.0.0.1:4310/?presenter=1
```

The technical evidence instrument remains at:

```text
http://127.0.0.1:4310/#instrument
```

## Presenter controls

- `→` next step
- `←` previous step
- `N` show/hide speaker notes
- `Esc` exit presenter mode
- `Space` replay the 3D recompile transition
- `B` original configuration
- `A` Oma configuration
- `D` change map
- `X` toggle X-ray
- `R` reset camera

## Recommended sequence

1. Category statement
2. Real building exterior
3. X-ray reveal
4. 704-search proof
5. Best observed outcomes
6. Energy recompile
7. Fabrication/space profile
8. Cost/carbon/structure profile
9. Pareto frontier
10. Full Oma architecture
11. Moat and compounding corpus
12. Final line

## Five-minute pre-meeting checklist

1. Connect the laptop to power.
2. Disable notifications and automatic updates.
3. Run `npm run build` once more.
4. Start the local preview server.
5. Open `/?presenter=1` and let both 3D models load fully.
6. Run the transition once so browser shaders and assets are warm.
7. Test Exterior, X-Ray, Systems, and Section modes.
8. Test the three optimization profiles.
9. Press `R` to reset camera before the meeting.
10. Keep `docs/investor_demo_script.md` open on another device.

## If WebGL fails

- Reload once.
- Close GPU-heavy applications.
- Confirm hardware acceleration is enabled in the browser.
- Use a Chromium-based browser.
- Keep screenshots of the hero, X-ray, search proof, transition-after state, architecture stack, and moat as backup.

## What not to volunteer in the opening pitch

Do not lead with the small direct annual electricity value of the narrow POC. It is accurate but distracts from the proof. Address it directly if asked: the scope was tiny; the mechanism is what scales.

Do not lead with negative tradeoffs. Explain that different objective profiles produce different optima and that Oma preserves the frontier. The technical evidence instrument remains available for full diligence.
