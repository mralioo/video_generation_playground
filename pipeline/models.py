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

2026-06-14 (ref-support update):
  - Added ref_style field: None = no refs, "image_urls" = Seedance-style
    (image_urls list + @Image1 anchor), "elements" = Kling-style (elements
    list with reference_image_urls + @Element1 anchor in prompt).
  - Added keyframe_param field: the API parameter name for the start/input
    frame ("image_url" for most models, "start_image_url" for Kling v3).
  - Added cost_per_ref field: extra USD per reference file uploaded (0.0
    for all current models — refs are included in the per-second rate).
  - kling-fast: enabled ref support via elements API, fixed max_duration
    10→15 (Kling v3 Pro supports up to 15s), keyframe_param corrected to
    "start_image_url".
  - wan-v2.2: fixed supports_negative False→True, supports_end_frame
    False→True (API verified: negative_prompt + end_image_url both accepted).
"""

# ─── Video generation models (fal.ai) ────────────────────────────────────────
#
# Field reference:
#   endpoint_i2v       fal endpoint for image-to-video
#   endpoint_t2v       fal endpoint for text-to-video
#   endpoint_ref       fal endpoint for reference-to-video (None if uses i2v endpoint)
#   endpoint_firstlast fal endpoint for first/last-frame-to-video (None if unsupported)
#   ref_style          None | "image_urls" | "elements"
#                        None        — refs not supported
#                        "image_urls"— Seedance: {image_urls:[kf]+refs, @Image1 anchor}
#                        "elements"  — Kling:    {elements:[{reference_image_urls:refs}],
#                                                  start_image_url:kf, @Element1 anchor}
#   keyframe_param     API parameter name for the starting frame
#                        "image_url"       (Seedance, Wan, LTX, Veo)
#                        "start_image_url" (Kling v3)
#   cost_per_sec       USD per second of generated video (no-audio baseline)
#   cost_per_ref       USD per additional reference file (0.0 = included in base rate)
#   audio_cost_per_sec USD per second when native audio is generated (None if n/a)
#   supports_refs      True = accepts reference images for style conditioning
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
        "label":             "Seedance 1 Pro Fast  ($0.0486/s)",
        "endpoint_i2v":      "fal-ai/bytedance/seedance/v1/pro/fast/image-to-video",
        "endpoint_t2v":      "fal-ai/bytedance/seedance/v1/pro/fast/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "ref_style":         None,
        "keyframe_param":    "image_url",
        "cost_per_sec":      0.0486,
        "cost_per_ref":      0.0,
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
        "note":              "Cheapest I2V workhorse",
    },
    "seedance-v1.5-pro": {
        "label":             "Seedance 1.5 Pro  ($0.052/s, end-frame + audio)",
        "endpoint_i2v":      "fal-ai/bytedance/seedance/v1.5/pro/image-to-video",
        "endpoint_t2v":      "fal-ai/bytedance/seedance/v1.5/pro/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "ref_style":         None,
        "keyframe_param":    "image_url",
        "cost_per_sec":      0.052,
        "cost_per_ref":      0.0,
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
        "note":              "Hero/normal scenes — end-frame control + native audio (720p)",
    },
    "seedance-v2-ref": {
        "label":             "Seedance 2.0 + Refs  ($0.2419/s, +$0/ref)",
        "endpoint_i2v":      "bytedance/seedance-2.0/fast/image-to-video",
        "endpoint_t2v":      "bytedance/seedance-2.0/fast/text-to-video",
        "endpoint_ref":      "bytedance/seedance-2.0/fast/reference-to-video",
        "endpoint_firstlast": None,
        "ref_style":         "image_urls",
        "keyframe_param":    "image_url",
        "cost_per_sec":      0.2419,
        "cost_per_ref":      0.0,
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
        "note":              "Hero scenes — up to 9 style-ref images + 3 ref videos",
    },
    "seedance-v2-norefs": {
        "label":             "Seedance 2.0 no refs  ($0.2419/s)",
        "endpoint_i2v":      "bytedance/seedance-2.0/fast/image-to-video",
        "endpoint_t2v":      "bytedance/seedance-2.0/fast/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "ref_style":         None,
        "keyframe_param":    "image_url",
        "cost_per_sec":      0.2419,
        "cost_per_ref":      0.0,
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
        "note":              "Quality baseline ablation — no refs",
    },
    "kling-fast": {
        "label":             "Kling v3 Pro  ($0.112/s, +$0/ref, max 15s)",
        # Kling v3 Pro uses start_image_url (not image_url) for the keyframe.
        # Refs are injected via the `elements` API: each element carries
        # reference_image_urls and is referenced in the prompt as @Element1.
        # endpoint_ref is the same i2v endpoint (elements are just extra params).
        "endpoint_i2v":      "fal-ai/kling-video/v3/pro/image-to-video",
        "endpoint_t2v":      "fal-ai/kling-video/v3/pro/text-to-video",
        "endpoint_ref":      "fal-ai/kling-video/v3/pro/image-to-video",
        "endpoint_firstlast": None,
        "ref_style":         "elements",
        "keyframe_param":    "start_image_url",
        "cost_per_sec":      0.112,
        "cost_per_ref":      0.0,
        "audio_cost_per_sec": 0.168,
        "supports_refs":     True,
        "max_refs":          3,
        "max_videos":        0,
        "supports_negative": True,
        "default_negative_prompt": "blur, distort, and low quality",
        "supports_end_frame": True,
        "duration_type":     str,
        "max_duration":      15,
        "extra_args":        None,
        "note":              "Best human realism + negatives — refs via elements API (@Element1, max 3)",
    },
    "veo-3.1": {
        "label":             "Veo 3.1  ($0.20/s, $0.40/s w/ audio)",
        "endpoint_i2v":      "fal-ai/veo3.1/image-to-video",
        "endpoint_t2v":      "fal-ai/veo3.1/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": "fal-ai/veo3.1/first-last-frame-to-video",
        "ref_style":         None,
        "keyframe_param":    "image_url",
        "cost_per_sec":      0.20,
        "cost_per_ref":      0.0,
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
        "note":              "Native ambient audio (scenes 21, 68, 69) — $0.030→$0.20/s corrected",
    },
    "wan-v2.2": {
        "label":             "Wan 2.2 A14B  ($0.06/s, negatives + end-frame)",
        "endpoint_i2v":      "fal-ai/wan/v2.2-a14b/image-to-video",
        "endpoint_t2v":      "fal-ai/wan/v2.2-a14b/text-to-video",
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "ref_style":         None,
        "keyframe_param":    "image_url",
        "cost_per_sec":      0.06,
        "cost_per_ref":      0.0,
        "audio_cost_per_sec": None,
        # API-verified: accepts negative_prompt string and end_image_url
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": True,
        "default_negative_prompt": None,
        "supports_end_frame": True,
        "duration_type":     str,
        "max_duration":      10,
        "extra_args":        {"resolution": "720p"},
        "note":              "Budget bulk scenes — negatives + end-frame fixed",
    },
    "ltx-video-13b": {
        "label":             "LTX Video 13B Distilled  (~$0.04/video, cheapest, i2v only)",
        # fal endpoint requires image_url (i2v only) and duration as '4s'/'6s'/'8s'
        "endpoint_i2v":      "fal-ai/ltx-video-13b-distilled",
        "endpoint_t2v":      None,
        "endpoint_ref":      None,
        "endpoint_firstlast": None,
        "ref_style":         None,
        "keyframe_param":    "image_url",
        "cost_per_sec":      0.004,
        "cost_per_ref":      0.0,
        "audio_cost_per_sec": None,
        "supports_refs":     False,
        "max_refs":          0,
        "max_videos":        0,
        "supports_negative": True,
        "default_negative_prompt": None,
        "supports_end_frame": False,
        "duration_type":     str,
        "duration_suffix":   "s",
        "valid_durations":   [4, 6, 8],
        "requires_keyframe": True,
        "max_duration":      8,
        "extra_args":        None,
        "note":              "Cheapest ~$0.04 flat — needs BG keyframe set, B-roll only",
    },
}

# ─── Still-image generation models (fal.ai) ──────────────────────────────────
#
# Field reference:
#   endpoint          fal endpoint for text-to-image
#   cost              USD per image at default (1K) resolution
#   params            extra args merged into every generation call
#   supports_negative True = model accepts a negative_prompt parameter
#   note              one-line quality / use-case label
#
# "Nano Banana" is fal.ai's product name for Google Gemini Image models.
# Nano Banana 2  = Gemini 3.1 Flash Image  ($0.08/img)
# Nano Banana Pro = Gemini 3 Pro Image     ($0.15/img) ← best photorealism

IMG_MODELS: dict[str, dict] = {
    # ── Google / Gemini ──────────────────────────────────────────────────────
    "nano-banana-pro": {
        "label":              "Gemini 3 Pro Image  ($0.15/img) ★ best realism",
        "endpoint":           "fal-ai/nano-banana-pro",
        "cost":               0.15,
        "params":             {"aspect_ratio": "16:9", "resolution": "1K"},
        "supports_negative":  False,
        "supports_ref_image": True,
        "ref_image_param":    "image_url",
        "note":               "Google Gemini 3 Pro Image — highest semantic realism, best for hero keyframes",
    },
    "nano-banana-2": {
        "label":              "Gemini 3.1 Flash Image  ($0.08/img, fast)",
        "endpoint":           "fal-ai/nano-banana-2",
        "cost":               0.08,
        "params":             {"aspect_ratio": "16:9", "resolution": "1K"},
        "supports_negative":  False,
        "supports_ref_image": True,
        "ref_image_param":    "image_url",
        "note":               "Google Gemini 3.1 Flash — fast + realistic, good balance",
    },
    # ── FLUX ────────────────────────────────────────────────────────────────
    "flux-kontext": {
        "label":              "FLUX Kontext Pro  ($0.04/img, image reference)",
        "endpoint":           "fal-ai/flux-pro/v1/kontext",
        "cost":               0.04,
        "params":             {"aspect_ratio": "16:9"},
        "supports_negative":  False,
        "supports_ref_image": True,
        "ref_image_param":    "image_url",
        "note":               "FLUX Kontext — best for BG generation from location reference image",
    },
    "flux-pro-ultra": {
        "label":              "FLUX 1.1 Pro Ultra  ($0.06/img, 2K)",
        "endpoint":           "fal-ai/flux-pro/v1.1-ultra",
        "cost":               0.06,
        "params":             {"safety_tolerance": "6"},
        "supports_negative":  False,
        "supports_ref_image": False,
        "ref_image_param":    None,
        "note":               "FLUX photorealism at 2K — landscape/environment keyframes",
    },
    "flux-pro": {
        "label":              "FLUX 1.1 Pro  ($0.050/img)",
        "endpoint":           "fal-ai/flux-pro/v1.1",
        "cost":               0.050,
        "params":             {"image_size": "landscape_16_9", "safety_tolerance": "6"},
        "supports_negative":  False,
        "supports_ref_image": False,
        "ref_image_param":    None,
        "note":               "FLUX Pro — reliable photorealism, good for atmosphere shots",
    },
    "recraft-v3": {
        "label":              "Recraft V3  ($0.04/img, realistic)",
        "endpoint":           "fal-ai/recraft/v3/text-to-image",
        "cost":               0.04,
        "params":             {"size": "landscape_16_9", "style": "realistic_image"},
        "supports_negative":  False,
        "supports_ref_image": False,
        "ref_image_param":    None,
        "note":               "Recraft V3 — #1 ranked T2I, good for costume / set pieces",
    },
    "flux-schnell": {
        "label":              "FLUX Schnell  ($0.003/img, draft only)",
        "endpoint":           "fal-ai/flux/schnell",
        "cost":               0.003,
        "params":             {"num_inference_steps": 4, "image_size": "landscape_16_9"},
        "supports_negative":  False,
        "supports_ref_image": False,
        "ref_image_param":    None,
        "note":               "Ultra-cheap draft — composition check only, low realism",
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
