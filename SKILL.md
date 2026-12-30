---
name: lifelike-3d-walk
description: Build or upgrade a phone-first web page of walk-in 3D places (history, travel, museum, training, wonders) with realistic people, a guide, roles, tours, day/night, weather and sound. Use when asked for something lifelike, walkable or "like I really went there" in a web page.
---

# Lifelike 3D walk-in pages

A ready engine (three.js) plus starter app. You write **scenes as data**; the engine already does walking, jumping,
climbing, solid surfaces, joystick, Expand (iPhone too) and Close, sky, day/night, weather, 3D sound, realistic people,
a guide, roles with tasks, tour stops, lifts, animals, installable phone app.

## Save tokens
1. Do **not** read `engine/src/walk/*`, `kit.js` or `data/people/*`. Read `references/scene-api.md`; `grep` the
   engine only for the one thing it does not answer.
2. Copy the engine into the project once, then only add files under `src/sites/` (and `src/models/` for big landmarks).
3. Test with `tools/check.mjs`: one line per scene. Open screenshots only for a FAIL, or look once at the contact sheet.
4. Keep a `notes.md` in the project: the scene list with done / not done, so a new session doesn't redo work.

## Workflow
1. **List every scene first** and show the list. For an existing page, keep its content and features.
2. `cp -r <this skill>/engine <project>/ && cd <project>/engine && npm install` then `python3 -I tools/build.py`.
3. **One sample first:** one scene and one person, close-up screenshot, get the person's OK before doing the rest.
4. Add scenes (copy `src/sites/demo.js`), list each in `src/sites/index.js`, set `app.json` (id, name, colour).
5. `python3 -I tools/build.py && node tools/check.mjs` (at most ~12 scenes per run: `IDS=a,b,c`), then
   `python3 -I tools/sheet.py build/*.png` and fix what looks fake or broken.
6. Check heights, dates and names against real sources; set each stop's evidence level and each scene's `real` note so
   imagined parts are labelled. Say plainly which facts were not checked.
7. Work through `references/checklist.md`, then ship `dist/<file>.html` (one file) or `app/` (needs https).
8. Report: what is done per scene, where it still falls short, what was not tried (above all a real phone).

## Read when needed
- `references/scene-api.md`: every scene field, building blocks, people and clothes.
- `references/lessons.md`: faults already met and their fixes. Read before debugging.
- `references/people.md`: the realistic people; changing faces; the higher-detail pipeline in `extras/people-hd/`.
- `references/checklist.md`: the quality bar.

Keep `engine/LICENSES.txt` with any copy you share; the page shows it under Credits.
