#!/usr/bin/env bash
# Hijra Video Pipeline — quick launcher
set -e
cd "$(dirname "$0")"

case "${1:-help}" in
  up|start)
    docker compose up -d
    echo "Dashboard → http://localhost:3000"
    ;;
  down|stop)
    docker compose down
    ;;
  build)
    docker compose build
    ;;
  restart)
    docker compose restart
    echo "Restarted → http://localhost:3000"
    ;;
  logs)
    docker compose logs -f
    ;;
  shell)
    docker exec -it hijra-backend bash
    ;;
  export)
    shift; python resolve_export.py --approved approved/ --out exports/resolve/ "$@"
    ;;
  assemble)
    shift; python assemble.py "$@"
    ;;
  test)
    python -m pytest tests/ -v
    ;;
  help|*)
    echo "Hijra Video Pipeline"
    echo ""
    echo "Usage: ./run.sh <command>"
    echo ""
    echo "Commands:"
    echo "  up / start    Build + start Docker stack (dashboard at :3000)"
    echo "  down / stop   Stop Docker stack"
    echo "  build         Rebuild Docker images"
    echo "  restart       Restart running containers"
    echo "  logs          Tail all container logs"
    echo "  shell         Open shell in backend container"
    echo "  export        Generate DaVinci Resolve EDL/FCPXML"
    echo "  assemble      FFmpeg final assembly"
    echo "  test          Run pytest suite"
    ;;
esac
