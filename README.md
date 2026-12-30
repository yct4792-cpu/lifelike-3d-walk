# lifelike-3d-walk

A skill and starter kit for making walk-in 3D web pages that run on a phone.

**Use it with Claude:** upload the zip as a custom skill (if your plan allows skills), or with Claude Code unzip it into
`~/.claude/skills/`. Then ask, for example: "Use lifelike-3d-walk to make a walkable factory safety tour with 3 scenes."

**Use it by hand:**

```sh
cd engine
npm install
python3 -I tools/build.py      # needs Python 3 with Pillow
node tools/check.mjs           # tests every scene in a headless browser
```
Open `dist/market-walk.html` to see the demo scene.

Tested on Linux only. The bundled test browser is Linux-only: on a Mac set `CHROME` to your Chrome program; on Windows
use WSL. Not tried on a real phone.

**Licences:** people and movements are Microsoft Rocketbox (MIT), graphics are three.js (MIT). Keep `LICENSES.txt` with
every copy. Check your organisation's rules before using the kit for company work or publishing what you make.
