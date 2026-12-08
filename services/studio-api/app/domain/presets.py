"""Starter templates and style presets for new projects."""

TEMPLATES = {
    "trailer": {
        "label": "Trailer",
        "desc": "60–90s cinematic trailer: cold open → world → conflict → escalating montage → title card → date",
        "target_duration": 75,
        "style": "cinematic-epic",
        "sections": ["Cold open", "The world", "Inciting moment", "Rising stakes", "Montage", "Title reveal", "Release / call to action"],
    },
    "hackathon-pitch": {
        "label": "Hackathon pitch",
        "desc": "90s: hook → problem → solution → live demo → tech → impact → team → ask",
        "target_duration": 90,
        "style": "tech-keynote",
        "sections": ["Hook", "Problem", "Solution", "Demo", "How it works", "Impact", "Team", "Call to action"],
    },
    "product-demo": {
        "label": "Product demo",
        "desc": "60s walkthrough built around screen recordings and UI screenshots",
        "target_duration": 60,
        "style": "clean-minimal",
        "sections": ["Hook", "The job to be done", "Walkthrough", "Key feature", "Results", "Call to action"],
    },
    "launch-teaser": {
        "label": "Launch teaser",
        "desc": "30s high-energy sizzle with kinetic type and fast cuts",
        "target_duration": 30,
        "style": "neon-cyber",
        "sections": ["Tease", "Reveal", "Three benefits", "Launch date"],
    },
    "explainer": {
        "label": "Explainer",
        "desc": "2 min narrated explainer with diagrams and calm pacing",
        "target_duration": 120,
        "style": "warm-documentary",
        "sections": ["Question", "Context", "How it works", "Example", "Why it matters", "Summary"],
    },
    "blank": {
        "label": "Blank",
        "desc": "Empty project — bring your own structure",
        "target_duration": 60,
        "style": "clean-minimal",
        "sections": [],
    },
}

STYLE_PRESETS = {
    "cinematic-epic": {
        "mood": "epic, suspenseful, emotional",
        "palette": ["#05070A", "#E0A458", "#F5F5F4", "#1F6F8B"],
        "grade": "cinematic",
        "motion_language": "slow push-ins that build, hard cuts to black between beats, accelerating montage cuts, "
                           "wide spaced title cards that fade in and out",
        "pacing": "builds from slow to fast",
        "visual_prompt": "anamorphic widescreen film still, dramatic chiaroscuro lighting, teal and amber grade, "
                         "atmospheric haze, epic scale, 35mm film grain",
    },
    "tech-keynote": {
        "mood": "confident, optimistic, premium",
        "palette": ["#0B0F19", "#34D399", "#F8FAFC", "#818CF8"],
        "grade": "cinematic",
        "motion_language": "slow push-ins on stills, smooth crossfades, kinetic titles that rise in",
        "pacing": "medium",
        "visual_prompt": "cinematic lighting, dark background with emerald accents, shallow depth of field, premium tech aesthetic",
    },
    "neon-cyber": {
        "mood": "electric, fast, bold",
        "palette": ["#07030F", "#F72585", "#4CC9F0", "#FFFFFF"],
        "grade": "vivid",
        "motion_language": "fast cuts on the beat, whip zooms, glitchy pixelize transitions, punchy caps titles",
        "pacing": "fast",
        "visual_prompt": "neon cyberpunk palette, magenta and cyan rim light, high contrast, futuristic",
    },
    "clean-minimal": {
        "mood": "clear, friendly, trustworthy",
        "palette": ["#FFFFFF", "#2563EB", "#0F172A", "#E2E8F0"],
        "grade": "none",
        "motion_language": "gentle pans, simple fades, lots of white space, lower-thirds for labels",
        "pacing": "medium",
        "visual_prompt": "clean minimal product photography, soft daylight, white and blue palette",
    },
    "warm-documentary": {
        "mood": "human, warm, thoughtful",
        "palette": ["#1C1917", "#F59E0B", "#FAFAF9", "#78716C"],
        "grade": "warm",
        "motion_language": "slow Ken Burns on photos, long dissolves, quiet serif-like titles",
        "pacing": "slow",
        "visual_prompt": "documentary photography, natural warm light, film grain, candid",
    },
    "bold-startup": {
        "mood": "playful, bold, energetic",
        "palette": ["#111111", "#FACC15", "#FFFFFF", "#FB7185"],
        "grade": "vivid",
        "motion_language": "slide transitions, pop-in stats, big numbers, confident cuts",
        "pacing": "fast",
        "visual_prompt": "bold flat colours, playful 3D illustration style, high saturation",
    },
}
