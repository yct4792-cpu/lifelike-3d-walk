# The realistic people

**In the starter** (`engine/`): 7 adult avatars (5 men, 2 women) and 12 motions from Microsoft Rocketbox (MIT), packed by
`tools/people.py` into `data/people/` (about 2 MB, inside the single HTML file). `src/walk/human.js` dresses them for each
place and time, swaps heads for variety, tints skin, adds postures, blinking and lip movement.

**Add or change faces** (only then; needs a few hundred MB of download):
```sh
pip install bpy pillow numpy
python3 -I tools/fetch_rocketbox.py /tmp/rb        # then edit CHARS in tools/people.py first if adding avatars
python3 tools/people.py /tmp/rb/files data/people
```
`fetch_rocketbox.py` has not been run end to end; check its output before relying on it.

**Higher detail** (`extras/people-hd/`, from a second project; reference code, not wired into the starter): more heads,
child avatars, clothes cut to the body at build time, smoother close-ups (curved triangle split), contact shadows, gaze
that follows the visitor, sitting and turning motions, statues from the same bodies. It loads one file per head only for
the scene being walked, so it suits a multi-file site better than one HTML file. About 13 MB of data for 20 faces.

Limits of both: modern library faces, clothes shaped rather than simulated, no recorded voices.
