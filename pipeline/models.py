"""
pipeline/models.py — single source of truth for all model registries.

Imported by app.py, generate_keyframes.py, generate_hijra.py, model_test.py.
To add a new model: add one entry here; all scripts pick it up automatically.
"""

# ─── Video generation models (fal.ai) ────────────────────────────────────────
#
# Field reference:
#   endpoint_i2v      fal endpoint for image-to-video
#   endpoint_t2v      fal endpoint for text-to-video
#   endpoint_ref      fal endpoint for reference-to-video (None if unsupported)
#   cost_per_sec      USD per second of generated video
#   supports_refs     True = accepts up to 9 image_urls for style conditioning
#   supports_negative True = accepts negative_prompt parameter
#   duration_type     int | str  — type the duration arg must be cast to
#   max_duration      maximum seconds this model accepts
#   extra_args        additional API args merged in automatically (or None)
#   note              one-line "best for" label used in cost tables

VIDEO_MODELS: dict[str, dict] = {
    "seedance-v1.5-fast": {
        "label":             "Seedance 1.5 Fast  ($0.022/s)",
        "endpoint_i2v":      "bytedance/seedance-1.5/fast/image-to-video",
        "endpoint_t2v":      "bytedance/seedance-1.5/fast/text-to-video",
        "endpoint_ref":      None,
        "cost_per_sec":      0.022,
        "supports_refs":     False,
        "supports_negative": False,
        "duration_type":     int,
        "max_duration":      8,
        "extra_args":        None,
        "note":              "Default workhorse — all Tier A & C",
    },
    "seedance-v2-ref": {
        "label":             "Seedance 2.0 + Refs  ($0.242/s)",
        "endpoint_i2v":      "bytedance/seedance-2.0/fast/image-to-video",
        "endpoint_t2v":      "bytedance/seedance-2.0/fast/text-to-video",
        "endpoint_ref":      "bytedance/seedance-2.0/fast/reference-to-video",
        "cost_per_sec":      0.242,
        "supports_refs":     True,
        "supports_negative": False,
        "duration_type":     str,
        "max_duration":      10,
        "extra_args":        None,
        "note":              "Hero scenes — up to 9 style-ref images",
    },
    "seedance-v2-norefs": {
        "label":             "Seedance 2.0 no refs  ($0.242/s)",
        "endpoint_i2v":      "bytedance/seedance-2.0/fast/image-to-video",
        "endpoint_t2v":      "bytedance/seedance-2.0/fast/text-to-video",
        "endpoint_ref":      None,
        "cost_per_sec":      0.242,
        "supports_refs":     False,
        "supports_negative": False,
        "duration_type":     str,
        "max_duration":      10,
        "extra_args":        None,
        "note":              "Quality baseline (ablation, no refs)",
    },
    "kling-fast": {
        "label":             "Kling v2.6 Pro  ($0.112/s)",
        "endpoint_i2v":      "fal-ai/kling-video/v2.6/pro/image-to-video",
        "endpoint_t2v":      "fal-ai/kling-video/v2.6/pro/text-to-video",
        "endpoint_ref":      None,
        "cost_per_sec":      0.112,
        "supports_refs":     False,
        "supports_negative": True,
        "duration_type":     str,
        "max_duration":      10,
        "extra_args":        None,
        "note":              "Faces & crowds — supports negative prompt",
    },
    "veo-3.1": {
        "label":             "Veo 3.1 + Audio  ($0.030/s)",
        "endpoint_i2v":      "fal-ai/veo3.1/image-to-video",
        "endpoint_t2v":      "fal-ai/veo3.1/text-to-video",
        "endpoint_ref":      None,
        "cost_per_sec":      0.030,
        "supports_refs":     False,
        "supports_negative": True,
        "duration_type":     str,
        "max_duration":      8,
        "extra_args":        None,
        "note":              "Native ambient audio (scenes 21, 68, 69)",
    },
    "wan-v2.2": {
        "label":             "Wan 2.2 A14B  ($0.06/s @ 580p, budget)",
        "endpoint_i2v":      "fal-ai/wan/v2.2-a14b/image-to-video",
        "endpoint_t2v":      "fal-ai/wan/v2.2-a14b/text-to-video",
        "endpoint_ref":      None,
        "cost_per_sec":      0.06,
        "supports_refs":     False,
        "supports_negative": False,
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
        "cost_per_sec":      0.004,
        "supports_refs":     False,
        "supports_negative": True,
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
