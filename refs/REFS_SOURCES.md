# Reference Sources — Hijra Project
# All sources below are free; check the license note per source before download.
# Drop downloads into the matching refs/ folder, then: python build_refs.py --prep --upload

---

## ⚠ Read first — three sourcing rules

1. **License tiers:** Pexels & Pixabay → free for commercial use, no attribution.
   Wikimedia Commons → free but license varies PER FILE (most are CC-BY or CC-BY-SA —
   keep a note of author/license if your video will be published). Dreamstime/iStock
   results that appear in searches are PAID — skip them.
2. **Respect rule:** the Wikimedia category for Jabal Thawr contains historic
   Ottoman *Siyer-i Nebi* miniatures depicting the Prophet ﷺ and Abu Bakr in the cave.
   **Do NOT download those files into refs/** — take only the landscape/terrain photos.
3. **Anachronism trap:** modern photos of Mecca show the Clock Tower, crowds in modern
   dress, railings, signage. Crop hard to rock/terrain only, or the model will copy
   modern elements into your 7th-century scenes.

---

## env_mountain_cave/  (scenes 18, 19, 57–60)

The real locations — strongest possible anchors:

- **Jabal Thawr (غار ثور):** https://commons.wikimedia.org/wiki/Category:Jabal_Thawr
  → take terrain/pilgrim-path photos (e.g. "Turkish Pilgrims at Jabal Thawr…2015.jpg",
  5184×3456). SKIP the Siyer-i Nebi miniature files (rule 2).
- **Jabal al-Nour (24 files):** https://commons.wikimedia.org/wiki/Category:Jabal_al-Nour
  → "Jabbal An-Nour (2024).jpg" 4000×3000, "Jabal al-Nur, Mecca (2).jpg" 4032×3024.
  Crop out any city skyline in the background.
- **Hira Cave (11 files):** https://commons.wikimedia.org/wiki/Category:Hira_Cave
  → real cave-mouth geometry and rock texture.
- **Other Makkah-region caves (34 files, incl. 4K Khasha'a Aljawabirah series):**
  https://commons.wikimedia.org/wiki/Category:Caves_in_Saudi_Arabia

## env_desert/  (scenes 1–4, 15, 30, 37, 39, 61)

- Pexels desert search (12,700+ free videos — stills + motion in one place):
  https://www.pexels.com/search/videos/desert%20camel/
- Pixabay desert videos (927+): https://pixabay.com/videos/search/desert/
- Search terms that match the Hejaz look: "Wadi Rum", "rocky desert", "desert
  mountains", "arid landscape" — prefer rocky/mountainous frames over pure Sahara
  dunes; the Mecca–Medina route is volcanic harrat and rocky badia.

## animals/  (camels, dove, sheep — scenes 57–63)

- Camel walking, single: https://www.pexels.com/video/camel-walking-in-desert-landscape-28806704/
- Caravan silhouette at sunset (aerial): https://www.pexels.com/video/camel-ride-14862729/
- Camel herd: https://www.pexels.com/video/camel-in-desert-18752156/
- Pixabay camel caravan (99+ clips): https://pixabay.com/videos/search/camel%20caravan/
- For scene 58: search Pexels stills for "spider web macro", "dove nest", "rock dove" —
  abundant CC0 macro material.
- Lean ewe / sheep for scene 61: Pexels "sheep portrait", "goat lying".

## motion/  (camera-movement refs — videos only)

Use the SAME Pexels/Pixabay video pages above, but choose by camera move, not content:
- `motion/aerial_drift/` → drone clips with slow constant drift (caravan aerials above)
- `motion/slow_dolly/`  → gimbal walk-throughs of canyons/old towns
- `motion/pov_walking/` → first-person hiking clips ("POV walk desert trail")
Remember: trim to one continuous move, ≤10 s — build_refs.py --prep does this.

## mecca_streets/  (scenes 7, 20, 22, 49, 51)

Old Mecca's mud architecture is gone; these preserve the exact vernacular:
- **AlUla Old Town** (mud-brick alleys, wooden doors):
  https://commons.wikimedia.org/wiki/Category:Al-%27Ula  + Pexels search "AlUla old town"
- **Najran mud-brick architecture / At-Turaif (Diriyah)** on Commons — search
  "Najran traditional architecture", "At-Turaif".
- Crop out tourists, lighting fixtures, restoration signage.

## kaaba_plaza/  (scenes 5, 8, 10, 33, 42, 64)

- Commons: https://commons.wikimedia.org/wiki/Category:Kaaba — **prefer the historic
  photographs (1880s–1940s)** in subcategories: pre-modern surroundings, no Clock
  Tower, low mud buildings around the mosque. These are your single best era anchor.
- Modern kiswa close-ups are fine for fabric texture only (crop to cloth).

## tents_bedouin/  (scenes 44–46, 60–63)

- Pexels/Pixabay search "bedouin tent", "goat hair tent", "nomad tent interior".
- Commons: search "Bedouin tent" — many ethnographic photos with hides, rugs,
  vessels matching the Umm Ma'bad interior.

## costume_arab/  (all human scenes)

- Commons ethnographic categories: "Traditional clothing of Saudi Arabia",
  historic Arabia photographs (late Ottoman / early 20th c. Bedouin portraits) —
  closest surviving record of pre-modern dress, fabrics, head-wraps.
- Avoid festival/fashion photos (modern tailoring, synthetic colors).

## costume_abyssinian/  (scenes 1–3, 30)

- Aksumite Empire reconstructions and museum artifacts: search Commons
  "Kingdom of Aksum", "Aksumite" → stelae, coins (royal regalia detail),
  illustrated warrior reconstructions (verify license per file — some
  reconstruction art is non-free).
- Ethiopian/Eritrean highland landscape + traditional dress photos for scene 30's
  Abyssinia market beats.

## night_moonlight/  (scenes 8–10, 19, 44, 46, 49, 54, 56)

- Pexels/Pixabay: "desert night stars", "full moon desert", "campfire night desert",
  "torch flame dark" — both stills (palette refs) and short clips (flicker motion).

---

## Suggested download quota per folder

| Folder | Images | Videos | Priority |
|---|---|---|---|
| env_mountain_cave | 6–8 | 1 | ★★★ (hero scenes 57–60) |
| env_desert | 5–6 | 2 | ★★★ |
| kaaba_plaza (historic) | 4–5 | 0 | ★★★ |
| mecca_streets | 5–6 | 1 | ★★ |
| animals | 4–5 | 2 | ★★ |
| tents_bedouin | 4 | 0 | ★★ |
| costume_arab | 5 | 0 | ★★ |
| costume_abyssinian | 4 | 0 | ★ (3 scenes only) |
| night_moonlight | 4 | 1 | ★★ |
| motion/* | 0 | 4–6 | ★★ |

~45 images + ~12 videos total ≈ one afternoon of curation. Quality gate before
upload: open each file full-screen and ask — would this frame pass as the 7th
century if cropped? No text, no modern objects, no protected figures.
