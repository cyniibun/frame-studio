# Frame

Frame is a local Mac app for short-form video. It cuts long videos into scene clips, keeps them in
searchable clip banks, and builds TikTok-style edits (clips + a song section + hook text) that export
as ready-to-post MP4s. Everything runs on your Mac: no account, no uploads, no paid API.

You bring your own footage and music. Frame does the cutting, organising and editing.

## What you need

- A Mac with Apple silicon (M1 or later)
- About 15 GB free: Python packages, the Whisper speech model (~0.5 GB) and the local AI model
- [Homebrew](https://brew.sh)

`setup.command` installs everything else:

| Tool | Why |
|---|---|
| Xcode Command Line Tools | builds Frame's small native window (`desktop/Clipper.m`) |
| FFmpeg | all video and audio work |
| Python 3.13 + `requirements.lock.txt` | the app, shot detection, Whisper transcription |
| [Ollama](https://ollama.com) + `qwen3.5:latest` | groups shots into scenes and suggests tags and captions, locally |
| yt-dlp (optional) | importing YouTube videos |

## Install

```bash
git clone https://github.com/cyniibun/frame-studio.git
cd frame-studio
./setup.command
```

Setup asks where your **library** should live (default `~/Movies/Frame Library`) and saves it in
`frame.json`. Then open Frame:

```bash
./Frame.command
```

Both files can also be double-clicked in Finder. If macOS blocks them the first time, right-click → Open.

The first launch shows a short tour, including a check of what is installed. Replay it any time from
**Tutorial** in the sidebar.

## How it works

1. **Library.** Inside your library folder make one folder per look or niche, named with a leading
   `!` (for example `!gaming` or `!city nights`), and put source videos in it.
2. **Clipping queue** (New batch). Choose a folder, Scan, pick a clipping style (or let Frame suggest
   one per video) and Start clipping. Frame detects cuts, transcribes speech and asks the local model
   to group shots into scenes. Clips are saved beside each original in a `clips/` folder. Originals
   are never modified.
3. **Clip library / Clip banks.** Review each video's scenes; browse, tag and collect clips.
4. **Audio library.** Add songs you have the rights to use. Frame finds the beat, can transcribe
   lyrics, and lets you mark the section used under your edits.
5. **Create videos.** Make drafts from clips + a song section + a hook, adjust them in the editor and
   export. Batch makes many drafts at once; Recipes save a reusable look. MP4s go to
   `<library>/Frame Exports`. Draft types:
   - **Video:** clips cut to the song, with optional photo flashes and stacks.
   - **StretchTok:** one clip stretched to 9:16 under a song section.
   - **Image:** one photo + hook, rendered as a 1080×1920 JPG for a TikTok Photo post.
   - **GIFTok:** a GIF looped under a song, fitted to the width.
   Looks include reframes, film bars, mirror, Invert/text effects, Solarize (SOLAR//NEG) and a clip-audio
   level mixed under the song.
6. **Review feed.** Scroll finished drafts one 9:16 card at a time, with optional TikTok / Reels / Shorts
   overlays to check safe areas, and keep or skip each with one key. Decisions persist and can be undone.

## Settings (`frame.json`)

`frame.json` sits in the project folder and is not committed. Environment variables override it.
Restart Frame after changing it.

| Key | Env var | Meaning |
|---|---|---|
| `library` | `FRAME_LIBRARY` | your media library folder (can be on an external drive) |
| `tiktok_account` | `FRAME_TIKTOK_ACCOUNT` | handle for the optional TikTok Studio scheduler; empty = off |
| `research_folder` | `FRAME_RESEARCH` | optional folder with a `state.json` of hook research |
| `keep_analysis` | `FRAME_KEEP_ANALYSIS` | `true` keeps grouping leftovers after clipping (default: deleted) |

```json
{ "library": "~/Movies/Frame Library", "tiktok_account": "" }
```

## Optional extras

- **TikTok Studio scheduler.** The Schedule page can upload exports to TikTok Studio in a dedicated
  browser. It stays off until you set `tiktok_account`, then needs
  `.venv/bin/python -m pip install -r requirements-schedule.txt` and
  `.venv/bin/python -m playwright install chromium`. Nothing is sent until you complete a dry run and
  turn on live scheduling. Automated posting can conflict with TikTok's rules; posting the exported
  MP4s yourself is always an option.
- **Send to phone.** Sends a hook-free render (or an image post) to your own iMessage so you can post
  from your phone with TikTok's native text. Exports flagged on the Schedule page go out automatically
  30 minutes before their slot. Needs Messages signed in on the Mac.
- **GIF search (Giphy, Tenor links).** Add GIFs to a clip bank from files or Giphy/Tenor links. With a
  Giphy API key, Create videos can search Giphy from the hook (the local model reads the joke's subtext
  and picks reaction faces and moods), and an optional auto-pull fills a GIF inbox you keep or dismiss.
  Searches stay under an hourly cap saved on disk. Keys never reach the browser or logs. Store them in
  the macOS Keychain: `security add-generic-password -U -s Frame -a giphy -w` (or see `.env.example`).
- **Optional local chat server.** Hook-to-GIF suggestions use Ollama. To try an OpenAI-compatible local
  server first (for example LM Studio or Atomic Chat), set `FRAME_ATOMIC_URL` and `FRAME_ATOMIC_MODEL`
  (and `FRAME_ATOMIC_API_KEY` if it needs a token).
- **Vocal isolation for lyrics.** Uses a separate environment:
  `python3.12 -m venv .venv-music && .venv-music/bin/pip install -r requirements-music.txt`.

## Command line

The clipping engine also runs on its own (more detail in `docs/ENGINE_NOTES.md`):

```bash
.venv/bin/python clipper.py analyze "/path/to/video.mp4"    # one video → output/<name>/review.html
.venv/bin/python clipper.py batch "/path/to/folder"          # every video in a folder
.venv/bin/python clipper.py export output/<name>/scenes.json # export reviewed scenes as clips
```

`.venv/bin/python clipping_app.py --browser` prints a local URL instead of opening the window, which
is handy for debugging in a browser.

## Where things are stored

- `output/` (in the project folder): analysis, caches, drafts, the audio library and app state. It
  holds your work, so keep it. It is ignored by git.
  To stay light, once a video's clips are exported and verified Frame deletes its grouping leftovers
  (low-res analysis preview, transcript, AI responses). It keeps the shot lists and scene data the
  library uses. Nothing is deleted if any clip fails the check.
- `<library>/!aesthetic/…/clips/`: exported clips, beside their sources.
- `<library>/Frame Exports/`: finished edits.

## For developers and coding agents

Start with [`AGENTS.md`](AGENTS.md) (stack, commands, project rules) and
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) (modules, data files, API routes, pipelines).
`CLAUDE.md` points Claude Code to the same files. What changed in each public update:
[`docs/CHANGELOG.md`](docs/CHANGELOG.md).

Where the project is heading (a product for labels and IP holders), what's decided and what's next:
[`docs/ROADMAP.md`](docs/ROADMAP.md).

## Tests

```bash
.venv/bin/python -m unittest discover -p 'test_*.py'
for t in test_*.cjs; do node "$t"; done
```

## Licence

Frame is proprietary software, not open source. All rights reserved; see [`LICENSE`](LICENSE). You may
view this repository, but copying, modifying, redistributing or using it needs the owner's written
permission. Bundled fonts are under the SIL Open Font License (see `ui/fonts/`). Use footage and
music you have the rights to.
