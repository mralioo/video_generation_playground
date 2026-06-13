#!/usr/bin/env bash
# Hijra Video Pipeline — quick launcher
# Usage: ./run.sh <command> [args…]
set -e
cd "$(dirname "$0")"
source venv/bin/activate 2>/dev/null || true

case "${1:-help}" in
  app|dashboard)
    streamlit run app.py
    ;;
  keyframes)
    shift; python generate_keyframes.py "$@"
    ;;
  batch)
    shift; python generate_hijra.py "$@"
    ;;
  test)
    shift; python model_test.py "$@"
    ;;
  export)
    shift; python resolve_export.py "$@"
    ;;
  assemble)
    shift; python assemble.py "$@"
    ;;
  help|*)
    echo "Hijra Video Pipeline"
    echo ""
    echo "Usage: ./run.sh <command> [options]"
    echo ""
    echo "Commands:"
    echo "  app           Launch the Streamlit dashboard"
    echo "  keyframes     Generate FLUX still candidates (--scene 008 --dry-run)"
    echo "  batch         CLI batch runner for all scenes (--dry-run --pilot)"
    echo "  test          Model comparison on scene 008 (--dry-run)"
    echo "  export        Generate DaVinci Resolve EDL/FCPXML (--approved approved/)"
    echo "  assemble      FFmpeg final assembly (--narration audio/narration.wav)"
    echo ""
    echo "Examples:"
    echo "  ./run.sh app"
    echo "  ./run.sh keyframes --scene 008 --dry-run"
    echo "  ./run.sh keyframes --scene 008"
    echo "  ./run.sh keyframes --select 008 2"
    echo "  ./run.sh test --dry-run"
    echo "  ./run.sh batch --dry-run"
    echo "  ./run.sh batch --pilot"
    ;;
esac
