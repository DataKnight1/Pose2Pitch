# Film

Source for the short film on the film page (`web/film/`). Its footage comes from the public demo, a
simulated match with invented teams. The music is synthesised by `score.py`, and no samples or
recordings are used.

## Rebuild

The film tools have their own environment, separate from the application:

```bash
python -m venv .film-venv
.film-venv/bin/python -m pip install -r scripts/film/requirements.txt
.film-venv/bin/python -m playwright install chromium
python scripts/portal/build_portal.py          # builds portal-dist/index.html
cd scripts/film
../../.film-venv/bin/python capture.py ../../portal-dist/index.html shots.json frames
../../.film-venv/bin/python score.py cues.json score.wav
../../.film-venv/bin/python compose.py edit.json pose2pitch-film.mp4
```

Before composing, two inputs need to exist:

- **The font:** convert `web/assets/fonts/archivo-latin.woff2` to `archivo.ttf` with fontTools.
- **The wordmark:** render `web/assets/brand/wordmark.svg` to a transparent `wordmark.png` 1,000 px wide.

## How each script works

- **`capture.py`** steps Chromium's virtual time one frame at a time, so 3D motion is smooth however
  fast the machine renders. Pages that never settle under virtual time are taken as stills, and the
  compositor pans across them.
- **`compose.py`** uses the compositing functions of the
  [cinetic-studio](https://github.com/Leonxlnx/cinetic) skill (`fx.py`). It expects the skill to be
  installed under `~/.claude/skills/cinetic-studio`.
- **FFmpeg** with libx264 encodes the film.

Each figure on screen comes from [docs/research.md](../../docs/research.md).
