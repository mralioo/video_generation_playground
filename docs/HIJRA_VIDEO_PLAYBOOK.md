# Hijra Audiobook Video — Production Playbook
# Platform: fal.ai | Scenes: 70 | Audio: not yet recorded

---

## 1. The core strategy: scene-anchored, not timeline-anchored

Since the audiobook recording doesn't exist yet, **do not generate against a timeline.
Generate against scenes.** The audio length problem is solved in the edit, not in generation.

### The four rules

**Rule 1 — Every clip must be stretchable.**
Prompt only *slow* motion: slow pans, slow dolly, drifting dust, flickering torchlight.
A slow clip can be retimed 0.75x–1.25x in Kdenlive/Shotcut with zero visible artifacts.
A 8-sec clip therefore covers anywhere from 6 to 10 seconds of narration. Fast action
(fleeing soldiers, birds attacking) cannot be stretched — generate 2 clips for those scenes instead.

**Rule 2 — Three-tier clip plan per scene.**

| Tier | What | When used in edit |
|---|---|---|
| A — Primary | The scene as written, 8–10 sec | Always |
| B — Extension | Same scene, different angle/detail (hands, feet, objects, sky) | If narration runs long |
| C — Atmosphere pool | Shared B-roll: desert vistas, Kaaba wide shots, Mecca streets, night sky, oil lamps | Fills any gap, any scene |

Generate all Tier A first (~70 clips). Generate Tier B only for dialogue-heavy scenes
(51, 59, 60–63) where narration will certainly exceed 10 sec. Build a Tier C pool of
~15 reusable atmosphere clips once.

**Rule 3 — Make a scratch narration NOW.**
Don't wait for the real recording. Paste the book text into any Arabic TTS
(e.g., ElevenLabs free tier, or `espeak-ng` locally) and get a rough per-scene duration.
This tells you which scenes need Tier B clips *before* you spend generation budget.
When the real recording arrives, you swap the audio track — the video plan barely changes.

**Rule 4 — Log every seed and prompt.**
The batch pipeline already logs JSONL. If a scene needs to be longer after the real audio
arrives, you regenerate from the same keyframe with the same prompt at duration=10 —
visual continuity preserved.

---

## 2. Image-to-video vs one-shot text-to-video — the decision

**Verdict: image-to-video (I2V) as default. This is not just a quality choice — it's how you
enforce the respect constraint deterministically.**

| | Text-to-video (one-shot) | Image-to-video (keyframe first) |
|---|---|---|
| Respect compliance (no face of النبي ﷺ / الصحابة) | ❌ Model decides composition — you find out *after* paying | ✅ You verify the still BEFORE animating. If the keyframe is compliant, the video is compliant |
| Historical accuracy (no modern objects) | ❌ Anachronisms appear randomly | ✅ Caught in the cheap still, not the expensive video |
| Character/costume consistency across 70 scenes | ❌ Drifts every generation | ✅ Reuse style-locked keyframes |
| Cost of a rejected attempt | Full video price | An image (~free–$0.03) |
| Where T2V wins | Pure atmosphere with no people (scenes 4, 8, 13, 53, 66) | — |

**The workflow:**
1. Generate keyframe stills free (Leonardo 150 tokens/day, or Gemini) using the scene prompt
2. Human review: respect ✓, era ✓, composition ✓ — reject costs nothing
3. Animate approved keyframes via fal.ai I2V with a *motion-only* prompt
4. For scenes where your **curated reference resources** matter most, use
   **Seedance 2.0 `reference-to-video`** — it accepts up to 9 reference images + 3 reference
   videos in one call, tagged as `@Image1`, `@Video1` in the prompt. This is exactly the
   "context video + reference images" pattern your Arabic template was written for.

---

## 3. Model selection on fal.ai

| Model (fal endpoint) | $/sec ≈ | Use for | Why |
|---|---|---|---|
| `bytedance/seedance-1.5/fast/image-to-video` | ~$0.02 | **Default — all Tier A & C** (≈60 of 70 scenes) | Cheapest production quality; excellent camera-direction following |
| `bytedance/seedance-2.0/fast/reference-to-video` | ~$0.24 | **Hero scenes with your curated references** (1–3, 57–59, 60–61) | Up to 9 ref images + 3 ref videos per call; native audio; start/end frame control |
| `fal-ai/kling-video/v2.6/pro/image-to-video` (or current Kling 3.0 endpoint) | ~$0.11–0.17 | Scenes with visible human faces of *ordinary* people (5, 22–23, 26–28, 33, 63) | Best face/human realism; supports negative prompts |
| `fal-ai/veo3.1/image-to-video` | ~$0.03 | Scenes where ambient audio adds value (2–3 birds, 21 prayer, 68 building) | Native synchronized audio |

**Prompting differences that matter (from fal's own guides):**
- **Seedance** wants cinematic direction in narrative sentences — "subject + movement, background + movement, camera + movement." It does **NOT use negative prompts** — phrase exclusions positively ("the man is seen only from behind") and rely on the keyframe.
- **Kling** wants structured prompts (scene → motion → technical) and **does** accept a `negative_prompt` parameter — put the full exclusion list there.
- **Seedance 2.0 reference mode**: write `@Image1 sets the environment, @Video1 defines the camera movement and pacing` directly in the prompt.

---

## 4. Respect & sensitivity implementation (technical, deterministic)

Your template's rules, converted into pipeline mechanics:

1. **POV scenes (16–18, 23–25, 36–40, 43, 48, 59–61)** — prompt as
   `"first-person POV camera, we see through his eyes, the camera IS the unseen person"`.
   The Prophet ﷺ is the camera. No face can exist. This is your scene file's own design — keep it.
2. **From-behind scenes (58 shadow, 14 grandfather)** — keyframe MUST be generated and
   approved first. The I2V prompt then contains zero face-related motion ("the figure remains
   facing away, camera holds behind him").
3. **Never animate a non-compliant keyframe** "hoping the video fixes it." It won't.
4. **Violent persecution scenes (27–29, 31, 39)** — keep implied, documentary-style:
   the raised whip, the heated iron approaching, the reaction shot, the shadow on the wall.
   Models reject explicit gore anyway, and implication is more powerful and more respectful.
   Scene 28 (استشهاد سمية) in particular: show the raised spear and cut to sky/fade — never the impact.
5. **The `respect_lock` column** in the CSV marks every sensitive scene. The generation script
   refuses to send those rows to text-to-video — keyframe path is mandatory for them.

---

## 5. Prompt formula used in the CSV

```
[SHOT TYPE] in [PLACE], [ERA]. [SUBJECT + slow MOVEMENT]. [BACKGROUND + movement].
Camera: [slow movement]. Lighting: [natural source]. Mood: [spiritual/tense/serene].
Style: photorealistic, cinematic historical epic, realistic cloth physics, volumetric light,
shallow depth of field. [RESPECT CLAUSE if applicable].
```

English prompts (models are trained mostly on English captions — measurably better adherence),
Arabic scene title kept in its own column for your team.

**Example — Scene 58 (الغار: العنكبوت والحمامة), the hero shot:**

*Keyframe prompt (image gen, free):*
> Extreme close-up of a delicate spider web stretched across the dark entrance of a small
> rocky cave, a grey dove resting beside a small nest on a ledge, 7th century Arabian desert
> mountain, cool pre-dawn moonlight, photorealistic, cinematic, shallow depth of field, no people, no text

*I2V motion prompt (Seedance):*
> The spider web trembles gently in a light breeze. Sandaled feet of several men appear in the
> background, pause, then walk away. The dove remains still. Camera: slow push-in toward the web,
> rack focus from web to the departing feet. Lighting: cold moonlight with warm torch glow
> receding. Mood: divine stillness, quiet tension.

*Negative prompt (Kling/Veo only):*
> faces, modern objects, text, watermark, cartoon, anime, distorted anatomy, gore

---

## 6. Example prompts to choose your model — run these 4 tests first (~$1.50 total)

Test the SAME scene (Scene 8: الكعبة ليلاً — safe, no people) on each model. Compare and commit.

```python
import fal_client

KEYFRAME = "https://your-host/kaaba_night_keyframe.png"  # generate free first
PROMPT = ("Wide establishing shot of the Kaaba at night surrounded by many stone idols, "
          "7th century Mecca, mud-brick houses in the distance. Thin clouds drift across "
          "a full moon, torch flames flicker around the plaza. Camera: very slow aerial "
          "dolly forward. Cool moonlight with warm torch accents. Photorealistic, "
          "cinematic historical epic, volumetric light.")

# Test 1 — Seedance 1.5 Fast (your budget workhorse) ≈ $0.13
r1 = fal_client.subscribe("bytedance/seedance-1.5/fast/image-to-video",
    arguments={"image_url": KEYFRAME, "prompt": PROMPT, "duration": 6})

# Test 2 — Seedance 2.0 Fast reference mode (hero scenes, uses YOUR curated refs) ≈ $1.45
r2 = fal_client.subscribe("bytedance/seedance-2.0/fast/reference-to-video",
    arguments={
        "prompt": PROMPT + " @Image1 sets the architecture and lighting style.",
        "image_urls": [KEYFRAME],          # add up to 9 of your curated reference images
        # "video_urls": ["https://..."],   # add up to 3 reference videos for motion style
        "resolution": "720p", "duration": "6", "aspect_ratio": "16:9",
        "generate_audio": False})

# Test 3 — Kling I2V (faces & humans) ≈ $0.70 — supports negative_prompt
r3 = fal_client.subscribe("fal-ai/kling-video/v2.6/pro/image-to-video",
    arguments={"image_url": KEYFRAME, "prompt": PROMPT, "duration": "5",
               "negative_prompt": "modern objects, text, watermark, cartoon, distorted anatomy"})

# Test 4 — Veo 3.1 (ambient audio: wind, distant crowd) ≈ $0.25
r4 = fal_client.subscribe("fal-ai/veo3.1/image-to-video",
    arguments={"image_url": KEYFRAME, "prompt": PROMPT, "duration": "8s"})
```

> Endpoint IDs evolve — before running, confirm the exact current IDs at
> https://fal.ai/models (search "seedance", "kling", "veo"). The script takes them from
> the CSV so updating is a one-column edit.

---

## 7. Budget projection

| Item | Qty | Model | Cost |
|---|---|---|---|
| Keyframes (2 candidates/scene) | ~140 imgs | Leonardo/Gemini free | $0 |
| Tier A primary clips | 70 × 8s | Seedance 1.5 fast | ~$12 |
| Iteration tax (regenerate ~40%) | 28 × 8s | Seedance 1.5 fast | ~$5 |
| Hero scenes upgraded | 10 × 8s | Seedance 2.0 ref / Kling | ~$15–20 |
| Tier B extensions | 15 × 8s | Seedance 1.5 fast | ~$3 |
| Tier C atmosphere pool | 15 × 10s | Seedance 1.5 fast | ~$3.5 |
| Model comparison tests | 4 clips | mixed | ~$2.5 |
| **Total** | ~150 clips | | **~$41–46** |

Well inside $120 — leaving room to upgrade more scenes to Seedance 2.0/Kling
after you see the pilot results.

---

## 8. Execution order

1. `pip install fal-client python-dotenv httpx` ; set `FAL_KEY`
2. Run the **4 model tests** (section 6) → pick defaults
3. Generate scratch TTS narration → note per-scene durations → mark long scenes for Tier B
4. Generate keyframes for scenes 1–10 (free) → review for respect + era → approve
5. `python generate_hijra.py --csv hijra_prompts.csv --pilot` (first 10 scenes)
6. Review pilot → adjust prompts → full run
7. Build Tier C atmosphere pool
8. Assemble rough cut against scratch narration → swap in real recording when ready
