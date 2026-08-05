# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Color Grading Engine — Premium Filter System

Provides cinematic color grading presets via FFmpeg colorbalance/curves
filters. Each preset emulates popular LUT looks used in professional
CapCut / DaVinci Resolve editing.

Presets:
  - moody_teal_orange  : Teal shadows + warm highlights (Hollywood blockbuster)
  - warm_golden        : Golden hour warmth
  - cold_blue_steel    : Cold, desaturated blue tones (thriller/docu)
  - vintage_fade       : Lifted blacks, faded film look
  - high_contrast_bw   : Dramatic black & white with contrast
  - pastel_dream       : Soft, pastel tones (beauty/lifestyle)
  - none               : No color grading applied

Also provides:
  - Film grain overlay (subtle)
  - Vignette (controllable)
"""

from dataclasses import dataclass
from typing import Optional


# ═══════════════════════════════════════════════════════════════════
#  PRESET DEFINITIONS
# ═══════════════════════════════════════════════════════════════════

# Each preset returns an FFmpeg filter string fragment.
# These are inserted between the base color (eq) and subtitles in the
# filter chain.

GRADE_PRESETS = {
    'moody_teal_orange': (
        # Teal shadows, orange highlights — Hollywood blockbuster look
        "colorbalance=rs=-0.12:gs=-0.05:bs=0.15:"
        "rm=0.08:gm=-0.02:bm=-0.06:"
        "rh=0.15:gh=0.05:bh=-0.10,"
        "curves=m='0/0 0.25/0.20 0.5/0.52 0.75/0.78 1/1'"
    ),
    'warm_golden': (
        # Golden hour warmth
        "colorbalance=rs=0.10:gs=0.05:bs=-0.08:"
        "rm=0.12:gm=0.06:bm=-0.10:"
        "rh=0.08:gh=0.04:bh=-0.05,"
        "curves=r='0/0 0.5/0.55 1/1':g='0/0 0.5/0.52 1/1':b='0/0 0.5/0.42 1/0.92'"
    ),
    'cold_blue_steel': (
        # Cold, desaturated blue — thriller / documentary
        "colorbalance=rs=-0.08:gs=-0.04:bs=0.12:"
        "rm=-0.06:gm=-0.02:bm=0.10:"
        "rh=-0.04:gh=0.02:bh=0.08,"
        "eq=saturation=0.85,"
        "curves=m='0/0.03 0.25/0.22 0.5/0.48 0.75/0.76 1/0.98'"
    ),
    'vintage_fade': (
        # Lifted blacks, faded film — nostalgic look
        "colorbalance=rs=0.06:gs=0.02:bs=-0.04:"
        "rm=0.04:gm=0.02:bm=0.02,"
        "curves=m='0/0.06 0.25/0.28 0.5/0.54 0.75/0.80 1/0.95':"
        "r='0/0.04 1/0.96':b='0/0.05 1/0.97',"
        "eq=saturation=0.90"
    ),
    'high_contrast_bw': (
        # Dramatic black & white with strong contrast
        "hue=s=0,"
        "curves=m='0/0 0.15/0.05 0.5/0.55 0.85/0.95 1/1',"
        "eq=contrast=1.25:brightness=0.01"
    ),
    'pastel_dream': (
        # Soft pastel tones — beauty / lifestyle
        "colorbalance=rs=0.06:gs=0.04:bs=0.08:"
        "rm=0.04:gm=0.06:bm=0.04:"
        "rh=0.02:gh=0.02:bh=0.03,"
        "curves=m='0/0.04 0.25/0.30 0.5/0.55 0.75/0.78 1/0.96',"
        "eq=saturation=0.88:brightness=0.03"
    ),
    'cool_restoration_blue': (
        # Cool blue steel — renovation / construction / restoration content
        # Less warm than teal_orange, more cold-neutral with subtle blue shift
        "colorbalance=rs=-0.10:gs=-0.02:bs=0.14:"
        "rm=-0.06:gm=0.00:bm=0.08:"
        "rh=-0.03:gh=0.02:bh=0.06,"
        "curves=m='0/0.02 0.25/0.22 0.5/0.50 0.75/0.78 1/0.99':"
        "r='0/0 0.5/0.47 1/0.97':b='0/0.02 0.5/0.54 1/1',"
        "eq=saturation=0.92:brightness=0.01"
    ),
}


# ═══════════════════════════════════════════════════════════════════
#  PUBLIC API
# ═══════════════════════════════════════════════════════════════════

def build_color_grade_filter(preset_name: str,
                              enable_vignette: bool = False,
                              vignette_strength: float = 0.3,
                              enable_grain: bool = False,
                              grain_strength: float = 0.015) -> Optional[str]:
    """
    Build FFmpeg filter string for a named color grade preset.

    Args:
        preset_name: One of the GRADE_PRESETS keys, or 'none'.
        enable_vignette: Add subtle edge darkening.
        vignette_strength: 0.0-1.0 (0.3 = subtle, 0.6 = moderate).
        enable_grain: Add film grain noise.
        grain_strength: Noise intensity (0.01-0.05).

    Returns:
        FFmpeg filter string fragment (no labels), or None if 'none'.
    """
    parts = []

    # Core color grade
    preset_name = preset_name.lower().strip()
    grade_filter = GRADE_PRESETS.get(preset_name)
    if grade_filter:
        parts.append(grade_filter)

    # Vignette (subtle edge darkening)
    if enable_vignette and vignette_strength > 0:
        # FFmpeg vignette: angle in radians, default PI/5.
        # Lower angle = more vignette. Map strength 0..1 → angle PI/3 .. PI/8
        import math
        angle = math.pi / 3 - (vignette_strength * (math.pi / 3 - math.pi / 8))
        parts.append(f"vignette=angle={angle:.4f}:mode=forward")

    # Film grain (subtle noise)
    if enable_grain and grain_strength > 0:
        # Use noise filter: allf = all frames, amount mapped
        amount = int(grain_strength * 500)  # 0.015 → ~7
        amount = max(1, min(30, amount))
        parts.append(f"noise=alls={amount}:allf=t+u")

    if not parts:
        return None

    return ','.join(parts)


def get_available_presets() -> list:
    """Return list of available color grade preset names."""
    return list(GRADE_PRESETS.keys()) + ['none']


def describe_preset(preset_name: str) -> str:
    """Return human-readable description of a preset."""
    descriptions = {
        'moody_teal_orange': 'Hollywood blockbuster — teal shadows, orange highlights',
        'warm_golden': 'Golden hour warmth — sunset tones',
        'cold_blue_steel': 'Cold thriller — desaturated blue steel',
        'cool_restoration_blue': 'Cool blue — renovation/construction content (default)',
        'vintage_fade': 'Nostalgic film — lifted blacks, faded colors',
        'high_contrast_bw': 'Dramatic black & white with strong contrast',
        'pastel_dream': 'Soft pastel — beauty and lifestyle content',
        'none': 'No color grading applied',
    }
    return descriptions.get(preset_name.lower(), 'Unknown preset')
