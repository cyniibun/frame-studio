# Frame: guide for coding agents

Frame is a local macOS app for short-form video: it clips long videos into scenes, keeps clip banks,
and builds TikTok-style edits (clips + song section + hook text) that export as MP4. Everything runs
on the user's Mac. Read this file first, then `docs/ARCHITECTURE.md` for the module map.

**Before suggesting product, business or infrastructure changes, read `docs/ROADMAP.md`.** It records
where the project stands (moving from a personal Mac tool to a product for labels and IP holders), the
decisions already made, and the planned order of work. Don't re-propose what it lists as decided. The code is proprietary (`LICENSE`), not open source.

## Stack (no build step)

- **Backend:** Python 3.13 standard-library HTTP server (`clipping_app.py`), bound to 127.0.0.1 with a
  random per-launch token in every URL. No web framework.
- **UI:** vanilla JavaScript + CSS in `ui/`, no bundler, no npm packages. Scripts are classic
  `<script>` tags that share globals (`api`, `esc`, `nav`, `view`, `frameConfig`, …).
- **Window:** a tiny Cocoa/WebKit host, `desktop/Clipper.m`, compiled with `clang` on first launch
  into `desktop/Frame.app` (not in git). It also provides native folder/file pickers and Trash.
- **Media:** FFmpeg/FFprobe (subprocess), PySceneDetect + OpenCV for cuts, faster-whisper for speech,
  a local Ollama model (`qwen3.5:latest`) for grouping shots into scenes, tags and captions.
- **Heavy work runs in child processes** (`assembly_worker.py`, `audio_worker.py`, `clipper.py`,
  `clip_tag_worker.py`), coordinated by file locks in `processing_slot.py`.

## Run, debug, test

```bash
./setup.command                                  # one-time install (Homebrew deps, .venv, Ollama model, frame.json)
.venv/bin/python clipping_app.py                 # native window
.venv/bin/python -B clipping_app.py --browser    # prints a URL; open it in a browser to debug
.venv/bin/python -m unittest discover -p 'test_*.py'
for t in test_*.cjs; do node "$t"; done          # UI logic tests (Node `vm`, no browser)
```

Only run one Frame backend per project folder at a time: they share `output/` and its locks.
Use `FRAME_LIBRARY=/tmp/some-folder` to test against a throwaway library.

## Rules that matter here

1. **Never modify or delete source media.** Originals are read-only; clips are written beside them in
   `clips/`, exports in `<library>/Frame Exports`. Anything the user deletes (clips, songs, drafts,
   exports) goes through macOS Trash (`move_to_trash`). Only Frame's own regenerable analysis files
   under `output/` are deleted directly, and only through `clip_storage`'s allow-list.
2. **`output/` is user data, not a cache.** It holds analyses, the audio library, drafts, recipes,
   the schedule and app state. Never bulk-delete it or `output/assembly`.
3. **New UI files must be allow-listed.** `Handler.do_GET` in `clipping_app.py` serves only named files
   from `ui/`. Add any new `.js`/`.css`/font there and to `ui/index.html`.
4. **Processing feedback is required** for every new long-running operation: show the current stage,
   elapsed time, and real done/total counts when a denominator exists. Use an indeterminate indicator
   otherwise; never invent percentages or ETAs. Support cancel where practical, keep progress when the
   user navigates away, and end in a clear success or actionable error. Details:
   `docs/PROCESSING_UX.md`.
5. **Share the processing slot.** Heavy audio/video work must go through
   `processing_slot.processing_slot(...)` (priorities: export > audio > clipping) so jobs don't fight
   for the CPU/GPU.
6. **Keep the project folder light.** After a source's clips export and verify, the queue deletes its
   grouping leftovers (see "Clipping pipeline" in `docs/ARCHITECTURE.md`). If you add a new generated
   file that is only needed during clipping, add it to `clip_storage.candidates`; if the app reads it
   later, do not.
7. **Per-machine settings live in `frame_config.py`** (`frame.json` / `FRAME_*` env vars). Do not
   hard-code paths, drives or account names. `frame.json` is gitignored.
8. **The TikTok Studio scheduler is optional and off without `tiktok_account`.** Never add code that
   posts without the existing dry-run + live-scheduling gates, and never test by publishing a real post.
9. **Preview must match export.** Text size in the editor preview is derived from libass metrics
   (`assemblyFontHeight` in `ui/assembly.js`). Adding a font means adding its height there; a test
   enforces it.
10. **Keep the UI polished and consistent:** reuse `ui/frame-controls.js` and existing CSS tokens
   (`--accent`, `--panel`, …); preserve scroll, selection and undo when re-rendering.
11. **Escape everything rendered into HTML** with `esc()`; POST endpoints check `Origin`.
12. **API keys stay on the server.** Read them only through `frame_secrets.get(name)`; never return
   them in an API response, render them in the UI, log them or commit them (`.env.local` is gitignored).
   Every `api.giphy.com` call goes through `giphy.HourlyLimit`.

## Where to start for common tasks

| Task | Start here |
|---|---|
| Clipping / scene detection | `clipper.py`, `clipping_modes.py`, `clipping_queue.py` |
| Clip banks, tags, collections | `clipping_app.py` (`bank`), `clip_tags.py`, `clip_collections.py`, `ui/app.js` |
| Songs, sections, lyrics, beats | `audio_library.py`, `audio_worker.py`, `music_beats.py`, `ui/audio.js` |
| Drafts, editor, export | `assembly.py`, `assembly_worker.py`, `ui/assembly.js` |
| Batch recipes | `recipes.py`, `ui/recipes.js` |
| Photo banks / photo blocks | `photo_library.py`, `photo_moments.py`, `ui/photos.js`, `ui/photo-blocks.js` |
| Image drafts, GIFToks, GIF import | `single_shot.py`, `ui/single-shot.js` |
| Review feed | `review_feed.py`, `ui/review-feed.js`, `ui/platform-chrome.js` |
| Giphy search, hook→GIF suggestions, GIF inbox | `giphy.py`, `hook_gifs.py`, `gif_inbox.py` |
| API keys | `frame_secrets.py` (Keychain → env → `.env.local`) |
| Scheduler | `schedule.py`, `schedule_worker.py`, `schedule_studio.py`, `ui/schedule.js` |
| First-launch tour | `ui/tour.js`, `ui/tour.css`, `api/config` + `api/tour` in `clipping_app.py` |
| Setup / settings | `setup.command`, `frame_config.py` |

## Tests

Add or update a test with every behaviour change. Python tests are `unittest` (`test_*.py`); UI logic
is tested by loading the `ui/*.js` sources into a Node `vm` context (`test_*.cjs`). Tests that need
optional dependencies (Playwright, a reference song) skip when they're missing. Verify UI changes in
the running app (`--browser` mode), not only with unit tests.
