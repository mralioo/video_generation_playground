#!/usr/bin/env python3
"""
migrate_csv_to_json.py — flat CSV → structured Sequence/Plan JSON.

Per compass_artifact_wf-b760a44d-e5d7-4ef3-8fd0-a9939c0884b1_text_markdown.md
§F.

Reads prompts/hijra_prompts.csv (70 rows), groups consecutive rows into
sequences using NARRATIVE_SEQUENCES (the fixed Hijra storyline — each entry is
one narrative beat made of one or more shots/plans), and writes
hijra_project.json (pipeline/schema.py: Project).

Each plan's `plan_prompt` is the existing CSV `prompt`, with any MAIN-block
text already baked into it (row 001 originally duplicated visual_style +
respect_rules verbatim) stripped — `resolve_cascade()` prepends MAIN itself,
so keeping it in `plan_prompt` too would render it twice.

Each sequence's `primary_prompt` is a short, shared scene-setting line for
that narrative beat (from NARRATIVE_SEQUENCES), so
resolve_cascade() == resolve_main(main) + primary_prompt + plan_prompt. This
adds shared context to every plan's resolved prompt — a deliberate content
change from the bare CSV `prompt`, on top of the row-001 dedup. Each
`Sequence.description` is a longer English narrative summary for the
dashboard only and never appears in resolve_cascade().

Usage:
  python migrate_csv_to_json.py                              # CSV → hijra_project.json
  python migrate_csv_to_json.py --csv prompts/hijra_prompts.csv --out hijra_project.json
  python migrate_csv_to_json.py --export-csv-only out.csv    # JSON → CSV (no re-migration)
"""

import argparse
import csv
import re
from pathlib import Path

from pipeline.cascade import resolve_cascade, resolve_main
from pipeline.compliance import RESTRICTED_FIGURES
from pipeline.schema import MainPrompt, PlanPrompt, Project, Sequence

CSV_DEFAULT = "prompts/hijra_prompts.csv"
JSON_DEFAULT = "hijra_project.json"

# The fixed Hijra storyline, grouped into narrative beats. Each beat becomes
# one Sequence; `start`/`end` are inclusive CSV `id` numbers (1-indexed,
# matching the zero-padded "001".."070" ids).
#
# `location` is a short display-only place/setting tag — NOT part of
# resolve_cascade(). `description` is a longer English narrative summary —
# also display-only. `primary_prompt` IS part of resolve_cascade(): a short
# shared visual/scene-setting line common to every plan in the beat (era,
# place, atmosphere). It deliberately avoids naming any RESTRICTED_FIGURES
# and avoids face-violation language, so it never adds new
# pipeline.compliance violations to a respect_lock plan's resolved prompt.
NARRATIVE_SEQUENCES: list[dict] = [
    {"start": 1, "end": 4,
     "location": "Mecca outskirts, desert — Year of the Elephant (Abraha's army and the bird flocks)",
     "description": "Abraha's army advances on Mecca to destroy the Kaaba; flocks of birds drop "
                     "stones on the soldiers, then disperse to reveal a calm, empty desert sky — "
                     "a sign of divine protection before the Prophet's birth.",
     "primary_prompt": "Establishing the Year of the Elephant: a vast open desert approach to Mecca "
                        "under a wide sky, with darkening flocks of small birds overhead."},
    {"start": 5, "end": 8,
     "location": "Mecca — the Kaaba plaza, idols, and city streets (pre-Islamic society)",
     "description": "A portrait of pre-Islamic Mecca: the Kaaba surrounded by stone idols, wealthy "
                     "men reveling, and a house marked ahead of the coming birth — the world the "
                     "Prophet will be born into.",
     "primary_prompt": "6th-century Mecca: narrow dirt streets between mud-brick houses surrounding "
                        "the Kaaba plaza, the Kaaba itself ringed by stone idols."},
    {"start": 9, "end": 13,
     "location": "Mecca and Persia — cosmic signs of the Prophet's birth "
                  "(the lit house, light over Mecca, Kisra's palace, the Magian fire-temple, the night sky)",
     "description": "On the night of the Prophet's birth, miraculous signs appear across the world: "
                     "a radiant light fills a Meccan house and spreads over the city, the fires of "
                     "the Persian fire-temples are extinguished, and the night sky itself brightens.",
     "primary_prompt": "On the night of his birth: a gentle, radiant light appears and spreads "
                        "— through a Meccan house and over the city, into Persia's palaces and "
                        "fire-temples, and across the night sky — a single sign occurring in several "
                        "places at once."},
    {"start": 14, "end": 15,
     "location": "Mecca and the desert outskirts — the Prophet's childhood",
     "description": "The Prophet's early childhood: a joyful welcome into his grandfather's household "
                     "in Mecca, and carefree days among Bedouin children in the desert encampments.",
     "primary_prompt": "Mecca and the surrounding badia encampments in the years of his childhood: "
                        "warm mud-brick interiors and dusty desert camps of 6th-century Arabian "
                        "family life."},
    {"start": 16, "end": 19,
     "location": "Mount Hira — the cave (POV shepherding, reconciliation, the ascent, and the first revelation)",
     "description": "Years before the revelation, the Prophet tends sheep and walks the streets of "
                     "Mecca settling a dispute between two men; he then climbs Mount Hira to its "
                     "cave, where on a moonlit night a column of light descends — the first revelation.",
     "primary_prompt": "Mount Hira and the hills outside Mecca, always seen in first-person POV — "
                        "quiet desert slopes by day, leading up to the small dark cave of Hira at night."},
    {"start": 20, "end": 25,
     "location": "Mecca — the Kaaba and Mount Safa (the secret call, public preaching, and first confrontations)",
     "description": "The Prophet begins calling people to Islam — first privately in the streets of "
                     "Mecca, then publicly from Mount Safa — and meets the first wave of mockery and "
                     "hostility from the Meccan elite.",
     "primary_prompt": "Mecca's streets, the Kaaba plaza, and the rocky rise of Mount Safa, in the "
                        "early days of the call to Islam — first-person POV throughout."},
    {"start": 26, "end": 31,
     "location": "Mecca — streets and the Kaaba (persecution of the early believers)",
     "description": "The early believers of Mecca face escalating persecution — dragged through the "
                     "streets, pinned under boulders in the sun, branded with hot iron, and martyred — "
                     "while a group of about twelve men and four women quietly migrates to Abyssinia.",
     "primary_prompt": "Mecca's streets and the open desert outside the city, where early believers "
                        "endure persecution at the hands of the Meccan elite — shown only as implied "
                        "threat, never impact."},
    {"start": 32, "end": 34,
     "location": "Mecca — believers' homes at night "
                  "(secret prayer, night gatherings, and the second migration to Abyssinia)",
     "description": "As persecution continues, the believers gather secretly at night to pray and "
                     "share news, and a larger group — about eighty people — quietly leaves Mecca "
                     "for a second migration to Abyssinia.",
     "primary_prompt": "Mecca by night: the interiors of believers' mud-brick houses where small "
                        "groups gather in secrecy to pray, and the city's edge where a quiet caravan "
                        "departs under cover of darkness."},
    {"start": 35, "end": 37,
     "location": "Mecca — Abu Talib's quarter (the boycott of the Hashimites)",
     "description": "The Meccan chiefs draft a written pact to boycott the Prophet's clan; the "
                     "Hashimites endure years of hunger camped in Abu Talib's quarter, while a "
                     "traveler near Mecca is robbed of his goods by hostile youths.",
     "primary_prompt": "Mecca's great hall facing the Kaaba where the chiefs conspire, and a rocky "
                        "ravine near the city where the boycotted clan camps in tents, gaunt with "
                        "hunger — the years of the boycott."},
    {"start": 38, "end": 38,
     "location": "Mecca — a graveyard (the Year of Sorrow)",
     "description": "The Year of Sorrow: the Prophet grieves at a fresh grave, marking the deaths of "
                     "his wife Khadijah and his uncle Abu Talib in the same year — a quiet, solitary "
                     "moment of loss.",
     "primary_prompt": "A simple desert graveyard outside Mecca at the close of the boycott years — "
                        "first-person POV, a fresh grave, mourners withdrawing one by one."},
    {"start": 39, "end": 42,
     "location": "Ta'if — the road, the town, and the orchard",
     "description": "The Prophet travels to Ta'if seeking support, is rejected and stoned by its "
                     "people, takes refuge in a walled orchard, and finds a moment of quiet beneath a "
                     "grapevine — a young traveling companion walks ahead throughout.",
     "primary_prompt": "The road to Ta'if, its courtyards, and a walled orchard outside the town — "
                        "first-person POV, a young dust-covered companion walking ahead through harsh "
                        "desert heat and hostile streets."},
    {"start": 43, "end": 46,
     "location": "Mecca — the Kaaba plaza and pilgrim camps (pilgrimage season)",
     "description": "During the pilgrimage season, caravans and crowds pour into Mecca and circle the "
                     "Kaaba's idols in the old rites; away from the crowds, six visitors from Yathrib "
                     "hear the message and a tent glows with quiet hope.",
     "primary_prompt": "Mecca during pilgrimage season: the Kaaba plaza crowded with pilgrims "
                        "circling the idols by day, and a Bedouin tent at the city's edge glowing "
                        "softly by night."},
    {"start": 47, "end": 48,
     "location": "Mecca outskirts at night, and the heavens (the first Ansar, and the Isra & Mi'raj)",
     "description": "At night outside Mecca, the first delegation from Yathrib pledges its support; "
                     "in the same period, the miraculous Night Journey and Ascension sends a streak "
                     "of light arcing from Mecca across the heavens.",
     "primary_prompt": "Night scenes around Mecca: a quiet gathering outside the city where an early "
                        "pledge of support is given, and the sky above Mecca where a path of light "
                        "arcs upward and away."},
    {"start": 49, "end": 53,
     "location": "Mecca — tents at night and Abu Bakr's house (the Hijra begins)",
     "description": "As the Hijra begins, believers slip out of Mecca in secret at night in small "
                     "groups; a larger pledge of allegiance is given by the people of Yathrib, and "
                     "final preparations are made inside a household readying travel provisions.",
     "primary_prompt": "Mecca by night as the Hijra begins: doors opening quietly onto dark streets, "
                        "small groups slipping away toward the desert, and a mud-brick house interior "
                        "where travel provisions are prepared."},
    {"start": 54, "end": 58,
     "location": "Mecca — the Prophet's house (the siege and the miraculous departure)",
     "description": "While Meccan chiefs conspire, armed men besiege the Prophet's house through the "
                     "night, but he slips away unseen; inside, the household receives the news, and a "
                     "young woman improvises a strap from her own belt to carry provisions toward the "
                     "Cave of Thawr.",
     "primary_prompt": "A house in Mecca on the night of the Hijra: armed men waiting outside in the "
                        "dark, the household within hearing the news and preparing supplies, and the "
                        "open desert beyond leading toward Thawr."},
    {"start": 59, "end": 63,
     "location": "The Cave of Thawr and the desert route toward Medina",
     "description": "Hiding in the Cave of Thawr, the travelers are sheltered by a spider's web and a "
                     "nesting dove at the entrance; on the desert route to Medina a pursuer is turned "
                     "back, and at a desert tent a starving ewe miraculously gives milk.",
     "primary_prompt": "The rocky Cave of Thawr and the open desert route toward Medina — "
                        "first-person POV throughout, with brief encounters along the way at a modest "
                        "desert tent."},
    {"start": 64, "end": 68,
     "location": "Desert encampment (Umm Ma'bad's tent) and Mecca seen from afar (awaiting news)",
     "description": "Back in Mecca, people sense something has happened and search the streets and "
                     "skies for news, while the city itself recedes into the distance as the journey "
                     "to Medina continues.",
     "primary_prompt": "Mecca's plaza and streets, its people unsettled and searching for news, and a "
                        "final long view of the city from afar, cradled between its mountains."},
    {"start": 69, "end": 70,
     "location": "Medina — building and praying in the mosque",
     "description": "Arrival in Medina: the believers build the first mosque from mud brick and palm "
                     "trunks, then gather inside to pray together — the Hijra complete, a new "
                     "community begun.",
     "primary_prompt": "A 7th-century oasis village in Medina: an open clearing where mud-brick walls "
                        "rise under palm trees, and a simple palm-roofed interior where the community "
                        "gathers in ordered rows to pray."},
]

# Named characters that appear in a plan's *director notes* but aren't part
# of RESTRICTED_FIGURES (so don't get auto-detected from plan_prompt text).
# Display-only — merged into Sequence.characters_present for the "main
# characters" summary; never affects resolve_cascade() or compliance.
EXTRA_CHARACTERS: dict[str, list[str]] = {
    "026": ["Bilal"],
    "029": ["Khabbab"],
    "036": ["Abu Talib"],
    "038": ["Khadijah"],
    "039": ["Zayd"],
    "041": ["Zayd"],
    "045": ["Abu Lahab"],
    "053": ["Asma"],
    "058": ["Asma"],
    "061": ["Suraqah"],
    "062": ["Umm Ma'bad"],
}


def _restricted_figures_in(text: str) -> list[str]:
    return [
        fig for fig in RESTRICTED_FIGURES
        if re.search(r"\b" + re.escape(fig) + r"\b", text, re.IGNORECASE)
    ]


def _strip_main_prefix(plan_prompt: str, main_text: str) -> str:
    """
    Drop a leading copy of the MAIN block (visual_style + ... + respect_rules
    + negatives) if a plan_prompt already contains it verbatim — resolve_cascade()
    prepends MAIN itself, so leaving it in plan_prompt would duplicate it.
    """
    if main_text and plan_prompt.startswith(main_text):
        return plan_prompt[len(main_text):].lstrip()
    return plan_prompt


def load_csv_rows(csv_path: str) -> list[dict]:
    with open(csv_path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def row_to_plan(row: dict, main_text: str) -> PlanPrompt:
    plan_prompt = _strip_main_prefix(row.get("prompt", "").strip(), main_text)
    ref_urls = [u.strip() for u in (row.get("ref_urls", "") or "").split("|") if u.strip()]
    return PlanPrompt(
        id=row["id"].zfill(3),
        scene_ar=row.get("scene_ar", ""),
        tier=row.get("tier", "A").strip() or "A",
        priority=row.get("priority", "normal").strip() or "normal",
        respect_lock=row.get("respect_lock", "no").strip().lower() == "yes",
        model=row.get("model", "seedance-v1.5-fast").strip(),
        duration=int(row.get("duration", 8) or 8),
        image_path=row.get("image_path", "").strip(),
        ref_urls=ref_urls,
        plan_prompt=plan_prompt,
        negative_prompt=row.get("negative_prompt", "").strip(),
        restricted_figures_present=_restricted_figures_in(plan_prompt),
        notes=row.get("notes", ""),
    )


def group_sequences(rows: list[dict], main: MainPrompt) -> list[Sequence]:
    """
    Group CSV rows into narrative-beat sequences per NARRATIVE_SEQUENCES,
    assigning sequential composite ids: sequences are "S001".."S018" (1-based
    index into NARRATIVE_SEQUENCES), and each plan within a sequence is
    "{seq_id}P{plan_num:03d}" (1-based within the sequence).

    Grouping is keyed by each row's 1-based position in the CSV (not its
    `id` column), so this stays idempotent across re-runs: `export_flat_csv`
    writes rows back out in the same sequence/plan order, so position ==
    original "001".."070" row number regardless of what `id` currently holds.
    """
    main_text = resolve_main(main)
    rows_by_pos = dict(enumerate(rows, start=1))

    sequences: list[Sequence] = []
    for seq_num, beat in enumerate(NARRATIVE_SEQUENCES, start=1):
        positions = [i for i in range(beat["start"], beat["end"] + 1) if i in rows_by_pos]
        if not positions:
            continue

        group = [rows_by_pos[i] for i in positions]
        seq_id = f"S{seq_num:03d}"
        plans = [row_to_plan(r, main_text) for r in group]

        characters = set()
        for pos, p in zip(positions, plans):
            characters.update(p.restricted_figures_present)
            characters.update(EXTRA_CHARACTERS.get(f"{pos:03d}", []))

        for plan_num, p in enumerate(plans, start=1):
            plan_id = f"{seq_id}P{plan_num:03d}"
            p.id = plan_id
            p.image_path = f"keyframes/{seq_id}/{plan_id}.png"

        sequences.append(
            Sequence(
                id=seq_id,
                title_ar=group[0].get("scene_ar", ""),
                description=beat.get("description", ""),
                primary_prompt=beat.get("primary_prompt", ""),
                location=beat["location"],
                characters_present=sorted(characters),
                plans=plans,
            )
        )
    return sequences


def migrate(csv_path: str, json_path: str) -> Project:
    rows = load_csv_rows(csv_path)
    project = Project()
    project.sequences = group_sequences(rows, project.main_prompt)
    Path(json_path).write_text(project.model_dump_json(indent=2), encoding="utf-8")
    return project


def export_flat_csv(project: Project, csv_path: str) -> int:
    """
    Flatten every plan back to the legacy CSV columns, with
    `prompt = resolve_cascade(...)`. Returns the row count written.
    """
    fieldnames = [
        "id", "scene_ar", "image_path", "ref_urls", "prompt", "negative_prompt",
        "model", "duration", "priority", "respect_lock", "tier", "notes",
    ]
    rows = []
    for seq, plan in project.all_plans():
        rows.append({
            "id": plan.id,
            "scene_ar": plan.scene_ar,
            "image_path": plan.image_path,
            "ref_urls": "|".join(plan.ref_urls),
            "prompt": resolve_cascade(plan, seq, project.main_prompt),
            "negative_prompt": plan.negative_prompt,
            "model": plan.model,
            "duration": plan.duration,
            "priority": plan.priority,
            "respect_lock": "yes" if plan.respect_lock else "no",
            "tier": plan.tier,
            "notes": plan.notes,
        })

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def archive_and_reset(
    project_path: str = "hijra_project.json",
    csv_path: str = "prompts/hijra_prompts.csv",
) -> tuple[Path, Path]:
    """
    Archive existing project files then reset the live project to empty sequences.

    - Copies hijra_project.json → hijra_project.legacy.json
    - Copies prompts/hijra_prompts.csv → prompts/hijra_prompts.legacy.csv
    - Overwrites hijra_project.json with an empty-sequences Project (keeps main_prompt)
    - Overwrites prompts/hijra_prompts.csv with header-only (no rows)

    Returns (backup_json_path, backup_csv_path).
    """
    import shutil as _shutil

    pp = Path(project_path)
    cp = Path(csv_path)

    bk_json = pp.with_suffix(".legacy.json")
    bk_csv = cp.with_name(cp.stem + ".legacy.csv")

    _shutil.copy2(pp, bk_json)
    _shutil.copy2(cp, bk_csv)

    empty = Project()
    pp.write_text(empty.model_dump_json(indent=2), encoding="utf-8")

    fieldnames = [
        "id", "scene_ar", "image_path", "ref_urls", "prompt", "negative_prompt",
        "model", "duration", "priority", "respect_lock", "tier", "notes",
    ]
    with open(cp, "w", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=fieldnames).writeheader()

    return bk_json, bk_csv


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", default=CSV_DEFAULT)
    ap.add_argument("--out", default=JSON_DEFAULT)
    ap.add_argument("--export-csv-only", metavar="PATH",
                    help="Skip migration; flatten an existing hijra_project.json to PATH")
    args = ap.parse_args()

    if args.export_csv_only:
        project = Project.model_validate_json(Path(args.out).read_text(encoding="utf-8"))
        n = export_flat_csv(project, args.export_csv_only)
        print(f"Exported {n} plans → {args.export_csv_only}")
        return

    project = migrate(args.csv, args.out)
    n_seq = len(project.sequences)
    n_plans = sum(len(s.plans) for s in project.sequences)
    multi = sum(1 for s in project.sequences if len(s.plans) > 1)
    print(f"Migrated {n_plans} plans into {n_seq} sequences ({multi} multi-plan) → {args.out}")


if __name__ == "__main__":
    main()
