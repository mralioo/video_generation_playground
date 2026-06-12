# Curated References — Structure & Prep Guide

Your references (images + short videos) feed **Seedance 2.0 reference-to-video** calls.
Hard limits per API call: **max 9 images + 3 videos**. So references are organized by
*category*, and each scene pulls only its relevant categories — never the whole library.

---

## 1. Folder structure

```
refs/
├── env_desert/          # open desert, dunes, rocky badia, heat haze
├── env_mountain_cave/   # rocky mountains, cave entrances (Hira / Thawr look)
├── mecca_streets/       # mud-brick alleys, wooden doors, dusty lanes
├── kaaba_plaza/         # Kaaba, plaza, idols era look (illustrative refs)
├── tents_bedouin/       # tents exterior/interior, hides, rugs, vessels
├── costume_arab/        # 6th-7th c. Arabian dress, fabrics, sandals
├── costume_abyssinian/  # Habesha regalia, army look (scenes 1-3)
├── night_moonlight/     # night palettes, torches, oil lamps, moon
├── animals/             # camels, she-camel, doves, sheep, horses
└── motion/              # SHORT VIDEOS ONLY — camera movement & pacing refs
    ├── slow_dolly/
    ├── pov_walking/
    └── aerial_drift/
```

Drop your files in. Filenames don't matter — folders are the tags.

## 2. Prep rules (what makes a reference work)

**Images** — minimum 1080p, sharp, well-lit, **zero text/watermarks/logos** (the model
copies them in), one clear subject per image. Prefer photos of real desert/architecture
over AI images when you have them — they anchor realism better.

**Videos** — these teach *camera movement and pacing*, not content. Trim to **5–10 s**,
720p+, single continuous move (one slow dolly, one POV walk), no cuts, no on-screen
text, audio irrelevant (stripped automatically). A 3-minute clip is a wasted upload —
the move you want is in 6 seconds of it.

**Respect rule applies to refs too:** no reference image/video may contain a depiction
of النبي ﷺ or the main companions. References define *environment, costume, light,
motion* — never the protected figures.

## 3. Scene → category mapping (`refs_map.csv`)

Pre-filled for the 11 `seedance-v2-ref` scenes. Edit freely; add rows if you upgrade
more scenes to the reference model. `motion` category is optional per scene.

```csv
scene_id,categories
001,env_desert|costume_abyssinian|animals
002,env_desert|costume_abyssinian
003,env_desert|costume_abyssinian|motion/slow_dolly
018,env_mountain_cave|env_desert|motion/pov_walking
030,env_desert|costume_arab|mecca_streets
048,kaaba_plaza|night_moonlight|motion/aerial_drift
056,mecca_streets|night_moonlight
059,env_mountain_cave|env_desert|animals
060,env_mountain_cave|night_moonlight
061,env_desert|animals|motion/pov_walking
063,tents_bedouin|animals|costume_arab
```

## 4. Workflow

```bash
# 1. Fill refs/ folders with your curated material
# 2. Prep + upload everything once (validates, trims videos, caches fal URLs):
python build_refs.py --prep --upload

# 3. Inject resolved ref URLs into the prompts CSV (fills the ref_urls column):
python build_refs.py --inject --csv hijra_prompts.csv --map refs_map.csv

# 4. Generate as usual — generate_hijra.py picks up ref_urls automatically:
python generate_hijra.py --csv hijra_prompts.csv --only 001 --dry-run
```

Selection logic when a scene's categories hold more than the API limit:
images are taken round-robin across the scene's categories (max 9, keyframe always
first), videos likewise (max 3). Uploads are cached in `refs_index.json` —
re-running never re-uploads unchanged files.

## 5. How refs appear in the prompt

`generate_hijra.py` already appends the tags if missing:
> "...@Image1 defines the visual style, lighting and environment. @Video1 defines the
> camera movement and pacing."

For finer control, write tags directly into a scene's prompt in the CSV, e.g. scene 001:
> "@Image1 and @Image2 define the Abyssinian royal regalia. @Image3 sets the desert
> environment. @Video1 defines the slow lateral dolly pacing."
(Numbering follows the order in `ref_urls` — keyframe first, then images, then videos.)
