"""Montage Studio shared kernel.

domain     the Project aggregate and its value objects (published language)
contracts  request / response / event messages exchanged between services
storage    shared media volume layout + ffmpeg helpers (probe, thumbnails, contact sheets)
keys       provider credentials: request-scoped > registered source > environment
worker     FastAPI scaffolding for worker services (health, errors, progress callbacks)
"""
