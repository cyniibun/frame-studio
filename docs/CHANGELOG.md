# Changelog

What changed in each update of this public repo. Newest first. For where the project is heading and what's
already decided, read [`ROADMAP.md`](ROADMAP.md).

## 2026-12-10: app update

The app is brought up to date with the owner's current local build (about 40 changes since the first
snapshot), with personal data and private tooling left out.

**New draft types**
- **Image drafts:** one photo + hook per draft, rotated across a photo bank, rendered as a 1080×1920 JPG for
  TikTok Photo posts. Create, batch, replace and bulk-export routes; image editor with blur-fill, crop or
  stretch fit; a phone copy without the hook.
- **GIFToks:** StretchTok drafts from GIF clips, looped on the GIF's own timing and fitted to the width with
  black bars top and bottom.
- Create videos gains a type filter (all, videos, images, GIFToks), draft badges, and drafts sectioned by day.

**GIFs**
- Import GIFs into clip banks from files or Giphy/Tenor links as one-scene clips. Animated WebP is read at its
  own frame timing; still images are pointed to photo banks.
- **Giphy search inside Add GIFs**, driven by the hook: the local model reads the hook's subtext and suggests
  reaction faces, scenes and moods (keyword fallback when no model is running). Named people and characters in
  the hook come first.
- **GIF auto-pull:** background restocking into a review inbox. Nothing reaches a bank until it's kept; kept
  picks teach the suggester, and a face dismissed three times is blocked.
- Giphy calls stay under a self-imposed hourly cap saved on disk.
- **API keys** are read on the server only (macOS Keychain, then env, then a gitignored `.env.local`), never
  sent to the browser and redacted from logs. See `.env.example`.

**Review feed**
- Scroll drafts one 9:16 card at a time and keep or skip each with one key; decisions persist and can be
  undone. Renders ahead, tolerates deleted drafts.
- Optional TikTok / Reels / Shorts overlay layer to check safe areas (TikTok measured; Reels and Shorts
  approximate).
- Full-size review renders with on-video controls; the close button sits top-left, clear of the action rail,
  and the rail is compact on short screens.

**Editor and looks**
- **Solarize** (SOLAR//NEG): solar, negative and black-and-white variants as a whole-frame look, matching
  between preview and export.
- **Clip audio** mixed under the song with a per-draft level.
- The timeline's hook and lyric rows redraw when the hook, saved hook, hook end or lyrics change.
- Preview audio no longer keeps playing after the preview closes.
- **New take** works far more often: it tries other bank clips first, then a new song section.

**Clip banks and performance**
- Sort clips newest, oldest or in source order, sectioned by day, with each clip's export date and time.
- Faster exports and Clip banks.
- Faster clip tagging: one frame per clip, batched through the processing slot, tags copied across clips of
  the same DJ set. Tag jobs started in another window are picked up.

**Scheduling and phone**
- **Send to phone on a timer:** flagged exports go out 30 minutes before their slot, with retries.

**YouTube import**
- Downloads now land on the clips' drive so large 4K merges don't fill the main disk. (Still marked for removal
  from the public release; see the roadmap.)

**Public-build differences from the owner's local build**
- The optional OpenAI-compatible chat server for GIF suggestions is off unless `FRAME_ATOMIC_URL` and
  `FRAME_ATOMIC_MODEL` are set; Ollama is the default.
- Drive-specific messages are generic ("Connect its drive…"), and personal names, accounts, research notes,
  internal plans and fixtures are left out, as in the first snapshot.

**Tests:** 414 Python tests (3 skipped for optional dependencies) and all UI tests pass on this snapshot.
A new test checks that every UI asset is served.

## 2026-12-08: roadmap, encoding

- `docs/ROADMAP.md`: encoding is an open decision, with findings on hardware encoders, OpenH264, a commercial
  x264 license, server-side x264, and AV1 / our own encoder as research tracks.

## 2026-11-30: roadmap and license

- Added `docs/ROADMAP.md` (status, decisions already made, roadblocks, order of work) and pointed `AGENTS.md`,
  `CLAUDE.md` and the README to it.
- Added a proprietary `LICENSE`: all rights reserved; viewing only without written permission.

## 2026-11-22: first public snapshot

- Frame as a runnable Mac app: `frame.json` config, `setup.command`, first-launch tour, agent guides
  (`AGENTS.md`, `CLAUDE.md`, `docs/ARCHITECTURE.md`).
