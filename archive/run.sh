#!/usr/bin/env bash
# Quick-start menu for the Hijra audiobook video pipeline.
# Run from /home/alioo/Desktop/hijra_project/
set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

# Activate venv if present
if [ -d "venv" ]; then
  source venv/bin/activate
fi

echo "=== Hijra Audiobook Video Pipeline ==="
echo ""
echo "1) Dry run        — cost estimate, no API calls"
echo "2) Pilot          — generate first 10 clips"
echo "3) Full batch     — generate ALL clips"
echo "4) Load Arabic prompts from prompts_arabic/"
echo "5) Review clips   — approve keepers"
echo "6) Assemble final — FFmpeg → exports/final_1080p.mp4"
echo "7) Playground     — test single clip interactively"
echo ""
read -rp "Choose [1-7]: " choice

case "$choice" in
  1)
    python batch_pipeline.py --prompts prompts/prompts.csv --dry-run
    ;;
  2)
    python batch_pipeline.py --prompts prompts/prompts.csv --pilot
    ;;
  3)
    python batch_pipeline.py --prompts prompts/prompts.csv
    ;;
  4)
    read -rp "Translate Arabic to English via Gemini? [y/N]: " trans
    if [ "$trans" = "y" ]; then
      python load_arabic_prompts.py --folder prompts_arabic/ --translate
    else
      python load_arabic_prompts.py --folder prompts_arabic/
    fi
    echo "Done — review prompts/prompts.csv before generating."
    ;;
  5)
    echo "Reviewing clips in raw_clips/ — y to keep, n to skip."
    shopt -s globstar nullglob
    for f in raw_clips/**/*.mp4; do
      echo ""
      echo ">>> $f"
      ffplay -autoexit "$f" 2>/dev/null
      read -rp "Keep? [y/N]: " k
      if [ "$k" = "y" ]; then
        cp "$f" approved/
        echo "  Copied to approved/"
      fi
    done
    count=$(ls approved/*.mp4 2>/dev/null | wc -l)
    echo "Review done. $count clip(s) approved."
    ;;
  6)
    python assemble.py \
      --approved approved/ \
      --narration audio/narration.wav \
      --music audio/bg_music.mp3 \
      --output exports/final_1080p.mp4
    ;;
  7)
    python playground.py
    ;;
  *)
    echo "Invalid choice."
    exit 1
    ;;
esac
