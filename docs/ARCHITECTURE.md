# Frame architecture

How the pieces fit, for anyone (or any coding agent) changing the code. Rules and commands are in
`../AGENTS.md`.

## Process model

```
Frame.command
  └─ clipping_app.py ─ ThreadingHTTPServer on 127.0.0.1:<random>/<token>/
        ├─ desktop/Frame.app (Clipper.m)  WebKit window showing ui/index.html; native pickers + Trash
        ├─ ScheduleWorker thread           optional TikTok Studio queue (idle without tiktok_account)
        └─ child processes, one job each, coordinated by processing_slot.py file locks:
             clipping_queue.py → clipper.py   shot detection, Whisper, Ollama grouping, clip export
             audio_worker.py                  waveform, beats, lyrics (Whisper), optional vocal isolation
             assembly_worker.py               draft preview / final MP4 render with FFmpeg
             clip_tag_worker.py               Ollama tags for saved clips
```

The UI polls JSON endpoints (`api/status`, `api/assembly`, …) about every 1.8 s while a job runs.
Jobs write their progress to JSON files under `output/`, so progress survives page reloads and app
restarts.

`processing_slot.py` ranks work: **export > audio > clipping**. Final exports skip the shared slot and
only queue behind other exports, so a long clipping job never blocks an export.

## Data layout

Per-machine settings: `frame.json` (see `frame_config.py`).

**Library folder** (`frame_config.LIBRARY_ROOT`, the user's media):

```
<library>/
  !aesthetic/            one folder per look/niche; the first folder level is the "aesthetic"
    …/source video.mp4   originals (never modified)
    …/clips/<source>_<id>_<mode>/NNN_<scene title>_<hash>.mp4   exported scene clips
    photos/<bank>/       imported photo banks
  Frame Exports/         finished edits from Create videos
```

**`output/`** in the project folder (app data, gitignored, never bulk-delete):

| Path | What |
|---|---|
| `batches/<id>/batch.json` | each clipping batch and its records; drives the Clip library |
| `queues/…`, `sports/` | clipping queue state, per-source analysis (`scenes.json`, `shots.json`, boards; grouping leftovers are pruned after export) |
| `clip-tags/` | `tags.sqlite3`, tag job, clip transcripts |
| `collections.json` | clip collections |
| `bank-aesthetics.json` | folders filed under an aesthetic without moving them |
| `audio/<song>/` | `song.json` (sections, word timings, beat grid), waveform peaks, caches |
| `assembly/<draft>/draft.json` | drafts (sequence, look, hook, audio snapshot); previews; `export.json` |
| `assembly/recipes.json`, `assembly/hooks.json` | batch recipes, saved hooks |
| `assembly/schedule/calendar.json` | scheduler calendar |
| `assembly/review.json` | review feed keep/skip decisions |
| `giphy/` | `api-calls.json` / `auto-calls.json` (hourly caps), `inbox.json` (GIF auto-pull inbox and kept pairs) |
| `photos/` | `photos.json`, `banks.json`, resized photo cache |
| `app-state.json` | UI state such as `tour_completed` |
| `.*.lock` | processing and metadata locks |

## Python modules

| Module | Role |
|---|---|
| `clipping_app.py` | HTTP server, `Studio` app state, every `api/*` route, native host build |
| `frame_config.py` | library/exports/TikTok-handle settings from `frame.json` and `FRAME_*` env |
| `clipper.py` | the clipping engine and its CLI (`analyze`, `batch`, `export`) |
| `clipping_modes.py` | clipping styles (Scenic, DJ, Sports, Vlog, …) and per-video suggestion |
| `clipping_queue.py` | recursive folder scan + resumable multi-video queue |
| `library.py` | batch library pages and records |
| `dj_cuts.py` | camera-angle continuity for fixed-camera DJ sets |
| `clip_storage.py` | opt-in cleanup of generated review assets |
| `clip_tags.py`, `clip_tag_worker.py` | clip tags and the local tagging job |
| `clip_collections.py` | collections of clips |
| `audio_library.py` | songs, sections, word timings, section snapshots handed to drafts |
| `audio_worker.py` | waveform / beat / lyric jobs |
| `music_beats.py` | tempo + beat grid, cut times |
| `music_separation.py` | optional vocal isolation (runs in `.venv-music`) |
| `tiktok_audio.py` | import a public TikTok post's sound |
| `assembly.py` | drafts: building sequences from clip pools, looks, validation, export paths |
| `assembly_worker.py` | FFmpeg render of previews and final exports, incl. ASS subtitles for text |
| `recipes.py` | saved batch recipes and the recipe runner |
| `photo_library.py`, `photo_moments.py` | photo banks; flash/stack photo blocks on the timeline |
| `hook_research.py` | optional: import hooks from a research `state.json` |
| `schedule.py`, `schedule_worker.py`, `schedule_studio.py`, `schedule_captions.py` | optional TikTok Studio scheduler (Playwright) and caption suggestions |
| `studio_capture.py` | read-only selector check for the Studio adapter |
| `phone_handoff.py` | send a hook-free render to the user's own iMessage |
| `single_shot.py` | image drafts (photo + hook → 1080×1920 JPG), GIFTok helpers, GIF import into clip banks |
| `review_feed.py` | review feed listing and persistent keep/skip decisions |
| `giphy.py` | Giphy search client with an on-disk hourly cap |
| `hook_gifs.py` | hook → Giphy searches via the local model (keyword fallback when it's off) |
| `gif_inbox.py` | background GIF auto-pull into a review inbox; kept picks teach `hook_gifs` |
| `frame_secrets.py` | server-side API keys: Keychain, then env, then `.env.local` |
| `processing_slot.py` | cross-process job priority locks |

## UI files (`ui/`)

| File | Role |
|---|---|
| `index.html` | shell: sidebar nav, `<main id="main">`, dialogs, script/style tags |
| `app.js` | globals (`api`, `esc`, `icon`, `nav`, `render`, `frameConfig`), Clip library, Clip banks, Clipping queue, startup |
| `audio.js` | Audio library and song editor |
| `assembly.js` | Create videos: draft list, create form, the draft editor, export |
| `recipes.js` | Recipes on the Create page |
| `photos.js`, `photo-blocks.js` | photo banks and photo timeline blocks |
| `schedule.js` | Schedule page |
| `single-shot.js` | image drafts, GIFToks, Add GIFs and the image editor on the Create page |
| `review-feed.js`, `platform-chrome.js` | review feed and its TikTok / Reels / Shorts overlay layer |
| `frame-controls.js` | styled replacements for native controls |
| `tour.js`, `tour.css` | first-launch tour (`startTour`, flag via `api/tour`) |
| `fonts/` | OFL fonts used in preview and export |

`render()` in `app.js` dispatches on the global `view`; `nav(view)` switches pages. Each page
re-renders `#main` from data fetched via `api(path, body?)` (GET without body, POST with JSON).

## API routes

All routes are under `/<token>/`. GET: `api/status`, `api/library`, `api/detail/<id>`, `api/modes`,
`api/config`, `api/bank`, `api/collections`, `api/audio`, `api/audio/<id>`, `api/assembly`,
`api/assembly/<id>`, `api/assembly/banks|catalog|storage`, `api/recipes`, `api/photos`, `api/hooks`,
`api/schedule`, plus media streams under `api/assembly/source|media/…`.
POST: `api/scan`, `api/start`, `api/stop`, `api/resume`, `api/choose-folder`, `api/tour`,
`api/bank/*`, `api/collections*`, `api/audio/*`, `api/assembly/*`, `api/recipes/*`,
`api/photos/*`, `api/schedule/*`, `api/cleanup`. GIFs: `api/bank/gif`, `api/gifs/status|search|suggest`,
`api/gifs/inbox[/keep|/dismiss]`, `api/gifs/autopull[/run]`. Review feed: `api/review/feed|decide|undo`. See `Handler.do_GET` / `do_POST` in
`clipping_app.py` for the exact list and payloads.

## Clipping pipeline (`clipper.py`)

1. Probe the source; reuse cached analysis if path, size and mtime match.
2. Detect shots (PySceneDetect/OpenCV) and draw shot contact sheets.
3. Transcribe speech with Whisper Small (CPU int8 by default) in a separate process.
4. Ask the local Ollama model to group shots into scenes, in batches, with the clipping style's
   prompt; results are cached per batch so runs resume.
5. Export scenes with FFmpeg (VideoToolbox H.264 by default) into the source's `clips/` folder.
6. Clean up (`clipping_queue.prune` → `clip_storage.prune_after_export`): verify every clip (present,
   playable, right duration), then delete `preview.mp4`, `speech.wav`, `transcript.json`,
   `group_v*.json` and `board_*.response.json`. Kept: `board_*.jpg`, `shots.json`, `scenes.json`,
   `source.json` (library thumbnails/shot lists, banks, and the early return when a source is re-run).
   Skipped when `keep_analysis` is set; any cleanup error is logged and never fails the clip.

## Draft pipeline (`assembly.py` → `assembly_worker.py`)

1. A song section snapshot fixes the duration (frames at 30 fps) and the cut times (beat grid or fixed
   interval).
2. `fill_layout` assigns eligible clips to each span; with reuse on it takes the least-used clip so the
   pool cycles.
3. The editor edits `draft.json` (sequence, in-points, speed, look, hook, lyrics) with revisions for
   undo and conflict checks.
4. Export renders each cut, burns text with libass via ASS subtitles, mixes the song, and writes
   H.264 High@4.1 + AAC to `<library>/Frame Exports`.
