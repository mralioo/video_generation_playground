"""
Load Arabic scene prompts from a folder and build prompts.csv for the batch pipeline.

Input folder layout — one .txt file per scene:
  prompts_arabic/
    001_intro.txt
    002_battle.txt
    ...

Each file contains ONE scene description (Arabic or English).
With --translate, Arabic text is auto-translated to English via Gemini before
writing to CSV (required because all video APIs only accept English prompts).

Usage:
  python load_arabic_prompts.py --folder prompts_arabic/ --translate
  python load_arabic_prompts.py --folder prompts_arabic/
"""

import argparse
import csv
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

DEFAULT_MODEL    = "seedance-v1.5-fast"
DEFAULT_DURATION = 6


def load_txt_folder(folder: str) -> list[dict]:
    folder_path = Path(folder)
    if not folder_path.exists():
        print(f"Folder not found: {folder}")
        sys.exit(1)
    txt_files = sorted(folder_path.glob("*.txt"))
    if not txt_files:
        print(f"No .txt files found in {folder}/")
        sys.exit(1)

    scenes = []
    for i, f in enumerate(txt_files, start=1):
        text = f.read_text(encoding="utf-8").strip()
        m = re.match(r"^(\d+)", f.stem)
        scene_id = m.group(1).zfill(3) if m else str(i).zfill(3)
        scenes.append({"id": scene_id, "raw": text, "file": f.name})
    return scenes


def translate_prompt(text: str, client) -> str:
    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=(
            "Translate the following Arabic scene description into a concise English "
            "video generation prompt (max 150 words, cinematic style, present tense). "
            "Output ONLY the English prompt, no explanation.\n\n" + text
        ),
    )
    return response.text.strip()


def build_csv(scenes: list[dict], translate: bool, output: str = "prompts/prompts.csv"):
    client = None
    if translate:
        try:
            from google import genai
            api_key = os.getenv("GOOGLE_API_KEY", "")
            if not api_key:
                print("GOOGLE_API_KEY not set in .env — skipping translation.")
                translate = False
            else:
                client = genai.Client(api_key=api_key)
                print("Translation enabled via Gemini Flash.")
        except Exception as e:
            print(f"Could not init Gemini: {e}\nFalling back to raw text.")
            translate = False

    rows = []
    for s in scenes:
        prompt = s["raw"]
        if translate and client:
            try:
                prompt = translate_prompt(s["raw"], client)
                print(f"  [{s['id']}] → {prompt[:80]}...")
            except Exception as e:
                print(f"  [{s['id']}] translation failed ({e}), using raw text")

        rows.append({
            "id":         s["id"],
            "image_path": "",
            "prompt":     prompt,
            "model":      DEFAULT_MODEL,
            "duration":   DEFAULT_DURATION,
            "priority":   "normal",
        })

    Path(output).parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["id", "image_path", "prompt", "model", "duration", "priority"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nWrote {len(rows)} scenes → {output}")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build prompts.csv from Arabic scene files")
    parser.add_argument("--folder",    default="prompts_arabic", help="Folder of .txt scene files")
    parser.add_argument("--output",    default="prompts/prompts.csv")
    parser.add_argument("--translate", action="store_true", help="Auto-translate Arabic → English via Gemini")
    args = parser.parse_args()

    scenes = load_txt_folder(args.folder)
    print(f"Found {len(scenes)} scene files in {args.folder}/")
    build_csv(scenes, translate=args.translate, output=args.output)
