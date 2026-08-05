# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Text Overlay Engine — Hook & Moment Text System

Generates FFmpeg drawtext filters for:
  1. Hook text — Bold, attention-grabbing text in first 2 seconds
  2. Moment text — Key facts/quotes overlaid at AI-specified timestamps

Font Styles:
  - impact_red    : Bold Impact, red with black stroke
  - neon_white    : Modern sans-serif, white with cyan glow
  - minimal_clean : Light, thin font, small, bottom-third
  - glitch_effect : Distorted look via shadow offset

Animations:
  - kinetic_pop : Scale from 0→1 with overshoot (bounce)
  - typewriter   : Characters appear one by one
  - slide_in     : Slide from off-screen
  - fade         : Simple fade in/out
"""

from typing import List, Optional, Tuple
from dataclasses import dataclass


# ═══════════════════════════════════════════════════════════════════
#  FONT STYLE DEFINITIONS
# ═══════════════════════════════════════════════════════════════════

@dataclass
class FontStyle:
    """FFmpeg drawtext style parameters."""
    fontfile: str       # Font name (system font)
    fontsize: int
    fontcolor: str
    borderw: int        # Stroke width
    bordercolor: str
    shadowx: int
    shadowy: int
    shadowcolor: str


FONT_STYLES = {
    'impact_red': FontStyle(
        fontfile='Impact',
        fontsize=72,
        fontcolor='red',
        borderw=4,
        bordercolor='black',
        shadowx=3,
        shadowy=3,
        shadowcolor='black@0.6',
    ),
    'neon_white': FontStyle(
        fontfile='Arial Black',
        fontsize=52,
        fontcolor='white',
        borderw=3,
        bordercolor='cyan',
        shadowx=0,
        shadowy=0,
        shadowcolor='cyan@0.4',
    ),
    'minimal_clean': FontStyle(
        fontfile='Arial',
        fontsize=48,
        fontcolor='white@0.9',
        borderw=2,
        bordercolor='black@0.4',
        shadowx=1,
        shadowy=1,
        shadowcolor='black@0.3',
    ),
    'glitch_effect': FontStyle(
        fontfile='Courier New',
        fontsize=68,
        fontcolor='lime',
        borderw=3,
        bordercolor='magenta',
        shadowx=5,
        shadowy=-3,
        shadowcolor='red@0.7',
    ),
}


# ═══════════════════════════════════════════════════════════════════
#  POSITION MAPPING
# ═══════════════════════════════════════════════════════════════════

def _get_position_xy(position: str, canvas_w: int = 1080, canvas_h: int = 1920) -> Tuple[str, str]:
    """
    Map position name to FFmpeg drawtext x/y expressions.
    Returns (x_expr, y_expr) for drawtext.
    """
    positions = {
        'top_center': ('(w-text_w)/2', 'h*0.08'),
        'upper_center': ('(w-text_w)/2', 'h*0.15'),
        'center': ('(w-text_w)/2', '(h-text_h)/2'),
        'bottom_third': ('(w-text_w)/2', 'h*0.72'),
    }
    return positions.get(position, positions['top_center'])


# ═══════════════════════════════════════════════════════════════════
#  ANIMATION BUILDERS
# ═══════════════════════════════════════════════════════════════════

def _build_alpha_expr(animation: str, start: float, end: float) -> str:
    """
    Build FFmpeg alpha expression for text animation.
    Returns an expression string for the 'alpha' parameter.
    """
    dur = max(0.1, end - start)
    fade_in = 0.3
    fade_out = 0.3

    if animation == 'fade':
        # Simple fade in → hold → fade out
        return (
            f"if(lt(t\\,{start:.2f})\\,0\\,"
            f"if(lt(t\\,{start + fade_in:.2f})\\,(t-{start:.2f})/{fade_in:.2f}\\,"
            f"if(lt(t\\,{end - fade_out:.2f})\\,1\\,"
            f"if(lt(t\\,{end:.2f})\\,({end:.2f}-t)/{fade_out:.2f}\\,0))))"
        )
    elif animation == 'kinetic_pop':
        # Quick pop-in (0.15s) → hold → quick fade-out
        pop_dur = 0.15
        return (
            f"if(lt(t\\,{start:.2f})\\,0\\,"
            f"if(lt(t\\,{start + pop_dur:.2f})\\,(t-{start:.2f})/{pop_dur:.2f}\\,"
            f"if(lt(t\\,{end - fade_out:.2f})\\,1\\,"
            f"if(lt(t\\,{end:.2f})\\,({end:.2f}-t)/{fade_out:.2f}\\,0))))"
        )
    elif animation == 'typewriter':
        # Fade in character by character effect (approximated with fast fade-in)
        # True typewriter needs multiple drawtext filters; we approximate
        char_rate = 0.05  # seconds per "character appearance"
        long_fade = min(dur * 0.5, 2.0)
        return (
            f"if(lt(t\\,{start:.2f})\\,0\\,"
            f"if(lt(t\\,{start + long_fade:.2f})\\,(t-{start:.2f})/{long_fade:.2f}\\,"
            f"if(lt(t\\,{end - fade_out:.2f})\\,1\\,"
            f"if(lt(t\\,{end:.2f})\\,({end:.2f}-t)/{fade_out:.2f}\\,0))))"
        )
    elif animation == 'slide_in':
        # Slide from left — use x expression that changes over time
        # For alpha, just enable during window
        return (
            f"if(lt(t\\,{start:.2f})\\,0\\,"
            f"if(lt(t\\,{end:.2f})\\,1\\,0))"
        )
    else:
        # Default: simple enable
        return (
            f"if(lt(t\\,{start:.2f})\\,0\\,"
            f"if(lt(t\\,{end:.2f})\\,1\\,0))"
        )


def _build_x_expr(animation: str, position: str, start: float, end: float,
                   canvas_w: int = 1080) -> str:
    """Build x expression — special handling for slide_in."""
    base_x, _ = _get_position_xy(position, canvas_w)

    if animation == 'slide_in':
        slide_dur = 0.4
        # Slide from -text_w to target position
        return (
            f"if(lt(t\\,{start:.2f})\\,-text_w\\,"
            f"if(lt(t\\,{start + slide_dur:.2f})\\,"
            f"-text_w+(text_w+{base_x})*(t-{start:.2f})/{slide_dur:.2f}\\,"
            f"{base_x}))"
        )
    return base_x


# ═══════════════════════════════════════════════════════════════════
#  PUBLIC API
# ═══════════════════════════════════════════════════════════════════

def build_hook_text_filter(hook_text: str,
                            font_style: str = 'impact_red',
                            position: str = 'top_center',
                            display_start: float = 0.3,
                            display_end: float = 2.5,
                            canvas_w: int = 1080,
                            canvas_h: int = 1920) -> Optional[str]:
    """
    Build FFmpeg drawtext filter for the hook text overlay.

    Args:
        hook_text: Text to display (max ~8 words).
        font_style: Style key from FONT_STYLES.
        position: top_center | center | bottom_third.
        display_start: When to show (seconds).
        display_end: When to hide (seconds).

    Returns:
        FFmpeg drawtext filter string (no labels), or None if no text.
    """
    if not hook_text or not hook_text.strip():
        return None

    style = FONT_STYLES.get(font_style, FONT_STYLES['impact_red'])
    _, y_expr = _get_position_xy(position, canvas_w, canvas_h)
    x_expr = '(w-text_w)/2'

    # Kinetic pop animation for hook
    alpha_expr = _build_alpha_expr('kinetic_pop', display_start, display_end)

    # Escape text for FFmpeg drawtext
    safe_text = _escape_drawtext(hook_text)

    return (
        f"drawtext=text='{safe_text}':"
        f"fontfile='{style.fontfile}':"
        f"fontsize={style.fontsize}:"
        f"fontcolor={style.fontcolor}:"
        f"borderw={style.borderw}:"
        f"bordercolor={style.bordercolor}:"
        f"shadowx={style.shadowx}:shadowy={style.shadowy}:"
        f"shadowcolor={style.shadowcolor}:"
        f"x={x_expr}:y={y_expr}:"
        f"alpha='{alpha_expr}'"
    )


def build_moment_text_filters(moments: list,
                               canvas_w: int = 1080,
                               canvas_h: int = 1920) -> List[str]:
    """
    Build FFmpeg drawtext filters for text overlay moments.

    Args:
        moments: List of TextOverlayMoment objects or dicts with:
            text, start, end, position, font_style, animation.

    Returns:
        List of FFmpeg drawtext filter strings (no labels).
    """
    filters = []

    for m in moments:
        text = getattr(m, 'text', '') or m.get('text', '') if isinstance(m, dict) else m.text
        if not text or not text.strip():
            continue

        start = getattr(m, 'start', 0) if not isinstance(m, dict) else m.get('start', 0)
        end = getattr(m, 'end', 0) if not isinstance(m, dict) else m.get('end', 0)
        position = getattr(m, 'position', 'top_center') if not isinstance(m, dict) else m.get('position', 'top_center')
        font_style = getattr(m, 'font_style', 'impact_red') if not isinstance(m, dict) else m.get('font_style', 'impact_red')
        animation = getattr(m, 'animation', 'kinetic_pop') if not isinstance(m, dict) else m.get('animation', 'kinetic_pop')

        if end <= start:
            continue

        style = FONT_STYLES.get(font_style, FONT_STYLES['impact_red'])
        _, y_expr = _get_position_xy(position, canvas_w, canvas_h)
        x_expr = _build_x_expr(animation, position, start, end, canvas_w)
        alpha_expr = _build_alpha_expr(animation, start, end)
        safe_text = _escape_drawtext(text)

        filt = (
            f"drawtext=text='{safe_text}':"
            f"fontfile='{style.fontfile}':"
            f"fontsize={style.fontsize}:"
            f"fontcolor={style.fontcolor}:"
            f"borderw={style.borderw}:"
            f"bordercolor={style.bordercolor}:"
            f"shadowx={style.shadowx}:shadowy={style.shadowy}:"
            f"shadowcolor={style.shadowcolor}:"
            f"x='{x_expr}':y={y_expr}:"
            f"alpha='{alpha_expr}'"
        )
        filters.append(filt)

    return filters


def _escape_drawtext(text: str) -> str:
    """Escape special characters for FFmpeg drawtext."""
    # FFmpeg drawtext needs these escaped
    text = text.replace("'", "\\'")
    text = text.replace(":", "\\:")
    text = text.replace("\\", "\\\\")
    text = text.replace("%", "%%")
    return text
