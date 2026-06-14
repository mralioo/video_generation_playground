"""
pipeline/models.py — single source of truth for all model registries.

Imported by app.py, generate_keyframes.py, generate_hijra.py, model_test.py.
To add a new model: add one entry here; all scripts pick it up automatically.

Registry audit (2026-06-14): corrected against
compass_artifact_wf-b760a44d-e5d7-4ef3-8fd0-a9939c0884b1_text_markdown.md
(fal.ai endpoints/prices verified June 2026). Two findings fixed here:
  - "seedance-v1.5-fast" pointed at a non-existent fal endpoint at the
    wrong price ($0.022/s) — corrected to the real cheap I2V workhorse
    `fal-ai/bytedance/seedance/v1/pro/fast/image-to-video` (~$0.0486/s).
  - "veo-3.1" was priced at $0.030/s, ~6.7x too cheap — corrected to the
    doc-verified $0.20/s (no audio) / $0.40/s (with audio).
See IMPLEMENTATION_REPORT.md for the full before/after table.
"""

# ─── Video generation models (fal.ai) ────────────────────────────────────────
#
# Field reference:
#   endpoint_i2v       fal endpoint for image-to-video
#   endpoint_t2v       fal endpoint for text-to-video
#   endpoint_ref       fal endpoint for reference-to-video (None if unsupported)
#   endpoint_firstlast fal endpoint for first/last-frame-to-video (None if unsupported)
#   cost_per_sec       USD per second of generated video (no-audio baseline)
#   audio_cost_per_sec USD per second when native audio is generated (None if n/a)
#   supports_refs      True = accepts up to `max_refs` image_urls for style conditioning
#   max_refs           max reference images accepted (0 if supports_refs is False)
#   max_videos         max reference videos accepted (0 if unsupported)
#   supports_negative  True = accepts negative_prompt parameter
#   default_negative_prompt  fallback negative_prompt when CSV doesn't supply one
#   supports_end_frame True = accepts an end_image_url / last-frame argument
#   duration_type      int | str  — type the duration arg must be cast to
#   max_duration       maximum seconds this model accepts
#   extra_args         additional API args merged in automatically (or None)
#   note               one-line "best for" label used in cost tables

VIDEO_MODELS: dict[str, dict] = {
    "seedance-v1.5-fast": {
        "label":             "Seedance 1 Pro Fast  ($0.0486/s, ~$0.243/5s)",
        # Corrected: bytedance/seedance-1.5/fast/image-to-video does not exist.
        "endpoint_i2v":      "fal-ai/bytedance/seedance/v1/pro/fast/image-to-video",
        # t2v sibling endpoint is unverified (not in fal.ai audit) — best-guess
        # symmetric name, kept only as a fallback if a row has no keyframe.
        "endpoint_t2v":      "fal-ai/bytedance/seedance/v1/pro/fast/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "cost_per_sec":      0.0486,
        "audio_cost_per_sec": None,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": False,
        "default_negative_prompt": None,
        "supports_end_frame": False,
        "duration_type":     int,
        "max_duration":      8,
        "extra_args":        None,
        "note":              "Cheapest I2V workhorse — corrected endpoint/price (was non-existent seedance-1.5/fast)",
    },
    "seedance-v1.5-pro": {
        "label":             "Seedance 1.5 Pro  ($0.052/s, end-frame + audio)",
        "endpoint_i2v":      "fal-ai/bytedance/seedance/v1.5/pro/image-to-video",
        # t2v sibling endpoint is unverified — best-guess symmetric name.
        "endpoint_t2v":      "fal-ai/bytedance/seedance/v1.5/pro/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "cost_per_sec":      0.052,
        "audio_cost_per_sec": 0.052,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": False,
        "default_negative_prompt": None,
        "supports_end_frame": True,
        "duration_type":     str,
        "max_duration":      8,
        "extra_args":        None,
        "note":              "Primary I2V — hero/normal scenes needing end-frame control + native audio (720p max)",
    },
    "seedance-v2-ref": {
        "label":             "Seedance 2.0 + Refs  ($0.2419/s)",
        "endpoint_i2v":      "bytedance/seedance-2.0/fast/image-to-video",
        "endpoint_t2v":      "bytedance/seedance-2.0/fast/text-to-video",
        "endpoint_ref":      "bytedance/seedance-2.0/fast/reference-to-video",
        "endpoint_firstlast": None,
        "cost_per_sec":      0.2419,
        "audio_cost_per_sec": 0.2419,
        "supports_refs":     True,
        "max_refs":          9,
        "max_videos":        3,
        "supports_negative": False,
        "default_negative_prompt": None,
        "supports_end_frame": False,
        "duration_type":     str,
        "max_duration":      10,
        "extra_args":        None,
        "note":              "Hero scenes — up to 9 style-ref images + 3 ref videos (≤12 files total)",
    },
    "seedance-v2-norefs": {
        "label":             "Seedance 2.0 no refs  ($0.2419/s)",
        "endpoint_i2v":      "bytedance/seedance-2.0/fast/image-to-video",
        "endpoint_t2v":      "bytedance/seedance-2.0/fast/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "cost_per_sec":      0.2419,
        "audio_cost_per_sec": 0.2419,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": False,
        "default_negative_prompt": None,
        "supports_end_frame": False,
        "duration_type":     str,
        "max_duration":      10,
        "extra_args":        None,
        "note":              "Quality baseline (ablation, no refs)",
    },
    "kling-fast": {
        "label":             "Kling v3 Pro  ($0.112/s, $0.168/s w/ audio)",
        # Corrected: bumped from v2.6 to v3 per fal.ai registry audit.
        "endpoint_i2v":      "fal-ai/kling-video/v3/pro/image-to-video",
        "endpoint_t2v":      "fal-ai/kling-video/v3/pro/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "cost_per_sec":      0.112,
        "audio_cost_per_sec": 0.168,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": True,
        "default_negative_prompt": "blur, distort, and low quality",
        "supports_end_frame": True,
        "duration_type":     str,
        "max_duration":      10,
        "extra_args":        None,
        "note":              "Best human-face realism & negatives — bumped v2.6→v3",
    },
    "veo-3.1": {
        "label":             "Veo 3.1  ($0.20/s, $0.40/s w/ audio)",
        "endpoint_i2v":      "fal-ai/veo3.1/image-to-video",
        "endpoint_t2v":      "fal-ai/veo3.1/text-to-video",
        "endpoint_ref":      None,
        # Foundation for future last-frame chaining (Phase 6, not wired yet).
        "endpoint_firstlast": "fal-ai/veo3.1/first-last-frame-to-video",
        # Corrected: was $0.030/s (~6.7x underpriced). Doc-verified $0.20/s
        # no-audio @720-1080p.
        "cost_per_sec":      0.20,
        "audio_cost_per_sec": 0.40,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": True,
        "default_negative_prompt": None,
        "supports_end_frame": False,
        "duration_type":     str,
        "max_duration":      8,
        "extra_args":        None,
        "note":              "Native ambient audio (scenes 21, 68, 69) — cost corrected $0.030→$0.20/s",
    },
    "wan-v2.2": {
        "label":             "Wan 2.2 A14B  ($0.06/s @ 580p, budget)",
        "endpoint_i2v":      "fal-ai/wan/v2.2-a14b/image-to-video",
        "endpoint_t2v":      "fal-ai/wan/v2.2-a14b/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "cost_per_sec":      0.06,
        "audio_cost_per_sec": None,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": False,
        "default_negative_prompt": None,
        "supports_end_frame": False,
        "duration_type":     str,
        "max_duration":      8,
        "extra_args":        {"resolution": "580p"},
        "note":              "Budget bulk scenes  ~$0.48/8s",
    },
    "ltx-video-13b": {
        "label":             "LTX Video 13B Distilled  (~$0.04/video, cheapest)",
        "endpoint_i2v":      "fal-ai/ltx-video-13b-distilled",
        "endpoint_t2v":      "fal-ai/ltx-video-13b-distilled",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "cost_per_sec":      0.004,
        "audio_cost_per_sec": None,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": True,
        "default_negative_prompt": None,
        "supports_end_frame": False,
        "duration_type":     str,
        "max_duration":      8,
        "extra_args":        None,
        "note":              "Cheapest  ~$0.04 flat — environment/B-roll",
    },
}

# ─── Still-image generation models (fal.ai FLUX) ─────────────────────────────

IMG_MODELS: dict[str, dict] = {
    "flux-schnell": {
        "label":    "FLUX Schnell  ($0.003/img, fast)",
        "endpoint": "fal-ai/flux/schnell",
        "cost":     0.003,
        "params":   {"num_inference_steps": 4, "image_size": "landscape_16_9"},
    },
    "flux-pro": {
        "label":    "FLUX 1.1 Pro  ($0.050/img, quality)",
        "endpoint": "fal-ai/flux-pro/v1.1",
        "cost":     0.050,
        "params":   {"image_size": "landscape_16_9", "safety_tolerance": "6"},
    },
}

# ─── Motion camera presets  (label, camera_text | None=custom) ───────────────

MOTION_PRESETS: list[tuple[str, str | None]] = [
    ("— None / static frame —",               ""),
    ("Very slow aerial dolly forward",         "Camera: very slow aerial dolly forward."),
    ("Slow push in toward subject",            "Camera: slow push in toward the subject."),
    ("Slow pull back — wide reveal",           "Camera: slow pull back to reveal the wider scene."),
    ("Slow lateral dolly  left → right",       "Camera: slow lateral dolly from left to right."),
    ("Slow lateral dolly  right → left",       "Camera: slow lateral dolly from right to left."),
    ("Slow tilt up  (ground → sky)",           "Camera: slow tilt up from ground level to the sky."),
    ("Slow tilt down  (sky → ground)",         "Camera: slow tilt down from sky to ground level."),
    ("Crane up — full scene reveal",           "Camera: slow crane up, gradually revealing the full scene."),
    ("Slow orbital arc around subject",        "Camera: slow orbital arc around the central subject."),
    ("Overhead drone drifting forward",        "Camera: overhead drone drifting slowly forward."),
    ("Locked-off wide establishing",           "Camera: locked-off wide establishing shot, absolutely no camera movement."),
    ("Subtle handheld organic drift",          "Camera: subtle handheld movement, slight organic drift."),
    ("First-person POV — steady walk",         "Camera: first-person POV, slow deliberate forward walk."),
    ("First-person POV — continuous",          "Camera: continuous first-person POV with deliberate pacing."),
    ("Tracking shot — following subject",      "Camera: tracking shot following the subject from behind."),
    ("Custom…",                                None),
]
