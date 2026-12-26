# Montage Studio

AI video studio for trailers, launch films and hackathon presentation videos. Bring source material
(images, clips, notes, a linked project folder). An agent crew analyses it, writes the script, voices it,
designs motion graphics and cuts the timeline. You then refine everything by hand in an editor that works
like an Adobe-style suite: Story · Bin · Create · Clip Lab · Edit · Crew · Export · History.

## Quick start

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY and/or OPENAI_API_KEY, GRADIUM_API_KEY, FAL_KEY
# put your material in place (both optional, read-only):
#   context/<your-project>/   docs + notes of the project the video is about
#   intake/<batch>/           images + clips (+ manifest.csv or photo.jpg.md notes)
make up                       # docker compose: 8 containers → http://localhost:3000
```

Without Docker: run `make install`, then `make db`, then `make dev`, and open http://localhost:8010.

## Typical flow for a trailer

1. **Story › Project context**: pick the linked folder, then click **Understand the project**. The context
   analyst writes the description and what's done so far, and fills in the brief.
2. **Bin › Intake**: import a batch with **Analyse with the crew** ticked. The asset analyst looks at every
   image and clip. It reads your source and notes, then records quality, usable time ranges, uses and a rights note.
3. **Crew › Full trailer pipeline** runs these steps in order:
   - script ⇄ critic
   - voice-over (Gradium)
   - motion graphics ⇄ critic
   - cut ⇄ critic
   - draft render

   Each step can also be run on its own.
4. **Edit / Clip Lab / Create**: adjust anything by hand: trim, regenerate a shot, edit the motion HTML.
5. **Export**: final render. It becomes a **final product** pinned to the checkpoint that produced it.
6. **History**: every AI step saves a checkpoint before and after, so you can preview or restore any version.

## A film from your pictures, by hand

**Edit › Pictures** is the quickest way, and it uses no outside service:

1. **Add pictures**: as many as you like; hundreds are fine. Drop them on the page, or take all from the bin.
2. **Put in order**: by day, by name, turned round or mixed. Or drag them (Shift and Ctrl choose several), or use the arrows (Alt + arrow keys).
3. **Style**: *Smooth*, *Gentle*, *Cinematic*, *Lively* or *Classic*. It chooses a fitting change between each two pictures, and lets
   the camera go to the faces. **To the beat** puts the changes on the beat of your music.
4. **Transition** (30 of them) and **Camera** (15) change the chosen shots, or all of them. They move under the mouse.
5. In **Shot**, click on the picture where the camera should look. *Show it whole* puts an upright picture on a blurred ground.

Titles and captions stay with their picture when it moves. Faces, brightness, the day and the beat are found in the `media` service
with OpenCV and numpy, on your machine.

### Why nothing shakes

ffmpeg's `zoompan` moves its window by whole pixels, so slow zooms jump ([ticket 4298](https://ffmpeg.org/pipermail/ffmpeg-trac/2025-April/073192.html)).
`services/media/app/compose.py` makes each frame itself, at parts of a pixel, and hands it to ffmpeg. Measured on a zoom of 6 s:

| | largest jump between two frames | frames in which the picture went backwards |
|---|---|---|
| `zoompan`, 960x540 | 1.42 px | 106 of 180 |
| now, 960x540 | 0.06 px | 0 |
| now, 1920x1080 | 0.09 px | 0 |

`make test` measures it again.

## Architecture

The app is split into DDD bounded contexts. Each one runs as its own Docker service, and they communicate
only through versioned JSON contracts.

| Service | Bounded context | Stack |
|---|---|---|
| `studio-api` | Production (project aggregate), Asset Library, History, orchestration, public API | FastAPI + Postgres |
| `media` | Media processing: probe, contact sheets, frames, Clip Lab edits, final render | FastAPI + ffmpeg |
| `generation` | Image, video and music generation | FastAPI + fal.ai / OpenAI |
| `voice` | Voice-over (Gradium default, ElevenLabs, OpenAI) | FastAPI |
| `motion` | Motion graphics: HTML/CSS animation → frame-exact MP4 | Node + Playwright Chromium + ffmpeg |
| `agents` | Creative intelligence: multi-agent crew with maker ⇄ critic refine loops | Node + OpenWorker harness |
| `frontend` | Studio UI | nginx + React (no build step) |
| `postgres` | Projects, checkpoints, event log, jobs, agent runs, products, settings | Postgres 16 |

Details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Layout

```
packages/studio_core/   shared kernel: domain model (published language), contracts, storage, keys, worker scaffold
packages/studio_js/     contract validation (Ajv) + tiny HTTP server for the Node services
contracts/schema/       JSON Schemas exported from studio_core (`make contracts`)
services/<name>/        one folder per service, each with its own Dockerfile
context/  intake/       your material (git-ignored, mounted read-only)
studio_data/            project media (shared volume)
```
