# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Emoji Overlay Engine v3 — PNG-based Overlay

Renders emojis as PNG images via Pillow, then overlays them
using FFmpeg's overlay filter with fade in/out.

FFmpeg drawtext CANNOT render color emojis (Segoe UI Emoji produces
invisible glyphs). This version renders each emoji to a transparent PNG,
then uses FFmpeg overlay with enable/alpha expressions for timing.

Features:
  - Full-color emoji via Pillow + Segoe UI Emoji font
  - Fade in/out alpha animation
  - Gemini-directed or sentiment-based placement
  - Large sizes (100-150px) for maximum visibility
"""

import os
import random
from dataclasses import dataclass
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont


@dataclass
class EmojiOverlay:
    """A single emoji overlay event"""
    emoji: str              # Actual Unicode emoji character
    x: int                  # X position on output canvas
    y: int                  # Y position on output canvas
    start: float            # Start time (seconds)
    end: float              # End time (seconds)
    font_size: int = 72     # Size for rendering
    png_path: str = ''      # Path to rendered PNG
    width: int = 150
    height: int = 150
    # ── v18 animation fields ──
    entry_animation: str = 'fade'       # bounce_in | spin_in | pop_scale | float_up | fade
    exit_animation: str = 'fade_out'    # fade_out | shrink_out | fly_off | dissolve
    motion_path: str = 'static'         # static | drift_up | oscillate | follow_face
    scale_pulse: bool = False           # Subtle scale pulsing
    layer_depth: int = 1                # Ordering (lower = behind)


# Emoji character mapping
REACTION_EMOJIS = {
    'fire': '🔥', 'laugh': '😂', 'shock': '😱', 'heart': '❤',
    'pray': '🙏', 'cry': '😢', 'angry': '😤', 'cool': '😎',
    'think': '🤔', 'wow': '😮', 'star': '⭐', 'clap': '👏',
    'skull': '💀', 'hundred': '💯', 'rocket': '🚀', 'eyes': '👀',
    'warning': '⚠', 'muscle': '💪', 'wave': '👋', 'thumbsup': '👍',
    'bomb': '💣', 'lightning': '⚡', 'crown': '👑', 'gem': '💎',
}

# Sentiment → emoji selections
SENTIMENT_REACTIONS = {
    'excitement': ['fire', 'rocket', 'hundred', 'star', 'lightning'],
    'joy': ['laugh', 'heart', 'clap', 'cool', 'crown'],
    'gratitude': ['pray', 'heart', 'clap', 'thumbsup'],
    'anger': ['angry', 'skull', 'fire', 'bomb'],
    'sadness': ['cry', 'pray'],
    'fear': ['shock', 'warning', 'eyes'],
    'danger': ['warning', 'shock', 'skull', 'bomb'],
    'surprise': ['shock', 'wow', 'eyes', 'lightning'],
    'humor': ['laugh', 'skull', 'hundred'],
    'love': ['heart', 'fire', 'star', 'gem'],
    'neutral': ['fire', 'hundred', 'cool', 'star', 'eyes', 'crown'],
}

# Position zones as (x_min%, x_max%, y_min%, y_max%)
POSITION_ZONES = [
    (0.72, 0.88, 0.08, 0.18),   # Top-right
    (0.05, 0.22, 0.08, 0.18),   # Top-left
    (0.75, 0.90, 0.30, 0.42),   # Mid-right
    (0.05, 0.20, 0.30, 0.42),   # Mid-left
    (0.78, 0.92, 0.50, 0.58),   # Lower-right
    (0.40, 0.60, 0.05, 0.12),   # Top-center
]


class EmojiOverlayEngine:
    """
    Generates emoji overlay data for FFmpeg drawtext rendering.
    Emojis are rendered DIRECTLY by FFmpeg using the system emoji font,
    producing full-color animated emojis.
    """

    def __init__(self, output_dir: str = 'temp/emojis',
                 emoji_size: int = 72,
                 max_overlays: int = 15):
        self.output_dir = output_dir
        self.emoji_size = emoji_size
        self.max_overlays = max_overlays
        os.makedirs(output_dir, exist_ok=True)

    def generate_from_gemini(self, emoji_directives,
                              video_width: int = 1080,
                              video_height: int = 1920) -> List[EmojiOverlay]:
        """
        Generate overlays from Gemini AI directives with precise positioning.
        Uses x_percent, y_percent, size_px from AI analysis.
        """
        print("  🎭 Generating emoji overlays from AI directives...")
        overlays = []

        for i, d in enumerate(emoji_directives[:self.max_overlays]):
            # Use AI-directed pixel position (x_percent, y_percent on output canvas)
            font_size = getattr(d, 'size_px', 150) or 150
            x_pct = getattr(d, 'x_percent', 0.5)
            y_pct = getattr(d, 'y_percent', 0.15)

            # Convert percent to pixel coords (clamped to canvas)
            x = int(x_pct * video_width) - font_size // 2
            y = int(y_pct * video_height) - font_size // 2
            x = max(10, min(x, video_width - font_size - 10))
            y = max(10, min(y, video_height - font_size - 10))

            overlays.append(EmojiOverlay(
                emoji=d.emoji,
                x=x, y=y,
                start=d.timestamp,
                end=d.timestamp + d.duration,
                font_size=font_size,
            ))

        print(f"  ✓ {len(overlays)} AI-directed emoji overlays")
        return overlays

    def generate_from_choreography(self, choreography_list,
                                     video_width: int = 1080,
                                     video_height: int = 1920) -> List[EmojiOverlay]:
        """
        Generate animated overlays from AI emoji_choreography directives.
        These have entry/exit animations, motion paths, scale pulse, etc.
        """
        print("  🎭 Generating choreographed emoji overlays...")
        overlays = []

        for i, ec in enumerate(choreography_list[:self.max_overlays]):
            font_size = getattr(ec, 'size_px', 150) or 150
            x_pct = getattr(ec, 'x_percent', 0.5)
            y_pct = getattr(ec, 'y_percent', 0.15)

            x = int(x_pct * video_width) - font_size // 2
            y = int(y_pct * video_height) - font_size // 2
            x = max(10, min(x, video_width - font_size - 10))
            y = max(10, min(y, video_height - font_size - 10))

            overlays.append(EmojiOverlay(
                emoji=ec.emoji,
                x=x, y=y,
                start=ec.timestamp,
                end=ec.timestamp + ec.duration,
                font_size=font_size,
                entry_animation=getattr(ec, 'entry_animation', 'bounce_in'),
                exit_animation=getattr(ec, 'exit_animation', 'fade_out'),
                motion_path=getattr(ec, 'motion_path', 'static'),
                scale_pulse=getattr(ec, 'scale_pulse', False),
                layer_depth=getattr(ec, 'layer_depth', 1),
            ))

        # Sort by layer_depth (lower first → rendered behind)
        overlays.sort(key=lambda o: o.layer_depth)
        print(f"  ✓ {len(overlays)} choreographed emoji overlays")
        return overlays

    def generate_from_captions(self, caption_lines,
                                video_width: int = 1080,
                                video_height: int = 1920,
                                min_interval: float = 3.0) -> List[EmojiOverlay]:
        """Generate emoji overlays based on caption sentiments."""
        print("  🎭 Generating reaction emoji overlays...")

        overlays = []
        last_time = -min_interval
        zone_idx = 0

        candidates = []
        for line in caption_lines:
            if line.sentiment != 'neutral':
                candidates.append(line)
            elif random.random() < 0.25:
                candidates.append(line)

        if len(candidates) < 5 and len(caption_lines) > 5:
            extras = [l for l in caption_lines if l not in candidates]
            random.shuffle(extras)
            candidates.extend(extras[:5])
            candidates.sort(key=lambda x: x.start)

        for line in candidates:
            if len(overlays) >= self.max_overlays:
                break
            if line.start - last_time < min_interval:
                continue

            sentiment = line.sentiment if line.sentiment in SENTIMENT_REACTIONS else 'neutral'
            emoji_key = random.choice(SENTIMENT_REACTIONS[sentiment])
            emoji_char = REACTION_EMOJIS[emoji_key]

            zone = POSITION_ZONES[zone_idx % len(POSITION_ZONES)]
            x = random.randint(int(zone[0] * video_width), int(zone[1] * video_width))
            y = random.randint(int(zone[2] * video_height), int(zone[3] * video_height))

            duration = random.uniform(1.8, 3.0)
            start = line.start + random.uniform(0.0, 0.3)
            end = min(start + duration, line.end + 0.8)

            overlays.append(EmojiOverlay(
                emoji=emoji_char,
                x=x, y=y,
                start=start, end=end,
                font_size=self.emoji_size,
            ))

            last_time = start
            zone_idx += 1

        print(f"  ✓ Generated {len(overlays)} emoji overlays")
        return overlays

    def generate_periodic_emojis(self, duration: float,
                                  video_width: int = 1080,
                                  video_height: int = 1920,
                                  interval: float = 4.0) -> List[EmojiOverlay]:
        """Fallback: generate emojis at regular intervals."""
        overlays = []
        t = 2.0
        zone_idx = 0
        all_keys = list(REACTION_EMOJIS.keys())

        while t < duration - 2.0 and len(overlays) < self.max_overlays:
            emoji_key = random.choice(all_keys)
            emoji_char = REACTION_EMOJIS[emoji_key]

            zone = POSITION_ZONES[zone_idx % len(POSITION_ZONES)]
            x = random.randint(int(zone[0] * video_width), int(zone[1] * video_width))
            y = random.randint(int(zone[2] * video_height), int(zone[3] * video_height))

            show_dur = random.uniform(1.8, 3.0)
            overlays.append(EmojiOverlay(
                emoji=emoji_char,
                x=x, y=y,
                start=t, end=t + show_dur,
                font_size=self.emoji_size,
            ))

            t += interval + random.uniform(-0.5, 0.5)
            zone_idx += 1

        print(f"  ✓ Generated {len(overlays)} periodic emoji overlays")
        return overlays

    def _position_from_label(self, label: str,
                              w: int, h: int, size: int) -> tuple:
        """Convert position label to (x, y) coordinates."""
        positions = {
            'top_right': (w - size * 2, int(h * 0.08)),
            'top_left': (size, int(h * 0.08)),
            'mid_right': (w - size * 2, int(h * 0.35)),
            'mid_left': (size, int(h * 0.35)),
            'bottom_right': (w - size * 2, int(h * 0.65)),
            'bottom_left': (size, int(h * 0.65)),
            'center': (w // 2 - size, int(h * 0.25)),
            'top_center': (w // 2 - size, int(h * 0.06)),
        }
        if label in positions:
            return positions[label]
        zone = random.choice(POSITION_ZONES)
        return (
            random.randint(int(zone[0] * w), int(zone[1] * w)),
            random.randint(int(zone[2] * h), int(zone[3] * h))
        )

    def render_emoji_png(self, emoji_char: str, size: int, index: int) -> str:
        """
        Render a single emoji to a transparent PNG.
        Downloads from Twemoji CDN (Twitter open-source emoji), 
        then scales up to desired size with Pillow.
        """
        import urllib.request
        import urllib.error
        
        png_path = os.path.join(self.output_dir, f'emoji_{index:03d}.png')
        
        # Convert emoji to hex codepoint(s) for Twemoji URL
        codepoints = '-'.join(f'{ord(c):x}' for c in emoji_char if ord(c) > 255)
        if not codepoints:
            codepoints = '1f525'  # fallback: fire emoji
        
        # Try Twemoji CDN
        twemoji_url = f'https://cdn.jsdelivr.net/gh/twitter/twemoji@14.0.2/assets/72x72/{codepoints}.png'
        
        try:
            tmp_dl = os.path.join(self.output_dir, f'dl_{index:03d}.png')
            urllib.request.urlretrieve(twemoji_url, tmp_dl)
            
            # Open and scale up to target size
            img = Image.open(tmp_dl).convert('RGBA')
            img = img.resize((size, size), Image.Resampling.LANCZOS)
            img.save(png_path, 'PNG')
            
            try:
                os.remove(tmp_dl)
            except OSError:
                pass
            
            return png_path
            
        except (urllib.error.URLError, Exception) as e:
            # Fallback: try without variant selectors (single codepoint)
            try:
                # Try just the first codepoint
                first_cp = codepoints.split('-')[0]
                alt_url = f'https://cdn.jsdelivr.net/gh/twitter/twemoji@14.0.2/assets/72x72/{first_cp}.png'
                urllib.request.urlretrieve(alt_url, tmp_dl)
                img = Image.open(tmp_dl).convert('RGBA')
                img = img.resize((size, size), Image.Resampling.LANCZOS)
                img.save(png_path, 'PNG')
                try:
                    os.remove(tmp_dl)
                except OSError:
                    pass
                return png_path
            except Exception:
                # Last resort: create a colored circle with text
                img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
                draw = ImageDraw.Draw(img)
                # Draw a bright orange circle as placeholder
                margin = size // 10
                draw.ellipse([margin, margin, size - margin, size - margin],
                           fill=(255, 140, 0, 200))
                img.save(png_path, 'PNG')
                return png_path

    def render_all_emojis(self, overlays: List[EmojiOverlay]) -> List[EmojiOverlay]:
        """Render all emoji overlays to PNG files."""
        for i, emo in enumerate(overlays):
            try:
                png_path = self.render_emoji_png(emo.emoji, emo.font_size, i)
                emo.png_path = png_path
                # Get actual image size
                with Image.open(png_path) as img:
                    emo.width, emo.height = img.size
            except Exception as e:
                print(f"  ⚠️  Emoji render failed ({emo.emoji}): {e}")
                emo.png_path = ''
        
        rendered = [e for e in overlays if e.png_path]
        print(f"  ✓ Rendered {len(rendered)}/{len(overlays)} emoji PNGs")
        return rendered

    def build_ffmpeg_overlay_filters(self, overlays: List[EmojiOverlay],
                                      input_label: str,
                                      base_input_idx: int) -> tuple:
        """
        Build FFmpeg overlay filter chain for emoji PNGs.
        Each emoji PNG is an additional input file, overlaid with animated
        entry/exit effects and optional motion paths.
        
        Args:
            overlays: List of EmojiOverlay with png_path set
            input_label: Current video stream label (e.g. "[vsub]")
            base_input_idx: Starting FFmpeg input index for emoji PNGs
        
        Returns: (filter_parts_list, final_output_label, input_paths_list)
        """
        if not overlays:
            return [], input_label, []
        
        filter_parts = []
        input_paths = []
        current_v = input_label
        
        for i, emo in enumerate(overlays):
            if not emo.png_path:
                continue
            
            inp_idx = base_input_idx + i
            input_paths.append(emo.png_path)
            
            duration = emo.end - emo.start
            fade_in = min(0.3, duration * 0.15)
            fade_out = min(0.3, duration * 0.15)
            
            # ── Build alpha expression based on entry/exit animation ──
            alpha_expr = self._build_emoji_alpha(emo, fade_in, fade_out)
            
            # ── Build x/y expressions for motion path ──
            x_expr, y_expr = self._build_emoji_position(emo)
            
            # ── Build scale expression for scale_pulse / entry animation ──
            scale_w, scale_h = self._build_emoji_scale(emo)
            
            out_label = f"[vemoji{i}]"
            enable_expr = f"between(t,{emo.start:.2f},{emo.end:.2f})"
            
            # Scale emoji input (with animation if needed)
            if scale_w and 't' in scale_w:
                # Animated scale — use expressions
                filter_parts.append(
                    f"[{inp_idx}:v]scale='{scale_w}':'{scale_h}':flags=lanczos:eval=frame,"
                    f"format=rgba[emoji_scaled{i}]"
                )
            else:
                filter_parts.append(
                    f"[{inp_idx}:v]scale={emo.width}:{emo.height}:flags=lanczos,"
                    f"format=rgba[emoji_scaled{i}]"
                )
            
            # Overlay with enable, position, and alpha
            filter_parts.append(
                f"{current_v}[emoji_scaled{i}]overlay="
                f"x='{x_expr}':y='{y_expr}':"
                f"enable='{enable_expr}':"
                f"format=auto"
                f"{out_label}"
            )
            current_v = out_label
        
        # Final rename
        if current_v != input_label:
            final_label = "[vemoji_out]"
            last_filter = filter_parts[-1]
            last_old_label = current_v
            filter_parts[-1] = last_filter.replace(last_old_label, final_label)
            current_v = final_label
        
        return filter_parts, current_v, input_paths

    def _build_emoji_alpha(self, emo: EmojiOverlay,
                            fade_in: float, fade_out: float) -> str:
        """Build alpha expression based on entry/exit animations."""
        s, e = emo.start, emo.end

        # Entry alpha ramp
        entry = emo.entry_animation
        if entry in ('bounce_in', 'pop_scale'):
            fade_in = min(0.15, fade_in)  # Quick pop
        elif entry == 'float_up':
            fade_in = 0.4

        # Exit alpha ramp
        exit_anim = emo.exit_animation
        if exit_anim == 'dissolve':
            fade_out = 0.5
        elif exit_anim == 'fly_off':
            fade_out = 0.2

        return (
            f"if(lt(t-{s:.2f},{fade_in}),"
            f"(t-{s:.2f})/{fade_in},"
            f"if(gt(t,{e - fade_out:.2f}),"
            f"({e:.2f}-t)/{fade_out},"
            f"1))"
        )

    def _build_emoji_position(self, emo: EmojiOverlay) -> tuple:
        """Build x/y expressions for motion path."""
        base_x = emo.x
        base_y = emo.y
        s = emo.start
        dur = max(0.1, emo.end - emo.start)

        motion = emo.motion_path

        if motion == 'drift_up':
            # Slow upward drift (20px over duration)
            x_expr = str(base_x)
            y_expr = f"{base_y}-20*(t-{s:.2f})/{dur:.2f}"
        elif motion == 'oscillate':
            # Gentle horizontal sway (±10px)
            x_expr = f"{base_x}+10*sin(2*PI*(t-{s:.2f})/{dur:.2f})"
            y_expr = str(base_y)
        elif motion == 'follow_face':
            # Simplified: slow diagonal drift
            x_expr = f"{base_x}+5*sin(PI*(t-{s:.2f})/{dur:.2f})"
            y_expr = f"{base_y}-10*(t-{s:.2f})/{dur:.2f}"
        else:
            # static
            x_expr = str(base_x)
            y_expr = str(base_y)

        # Entry animation position modifier
        entry = emo.entry_animation
        if entry == 'float_up':
            # Start 30px below, float up
            y_expr = f"{base_y}+30*(1-min(1,(t-{s:.2f})/0.4))"
        elif entry == 'spin_in':
            # Circular entry (approximate with x oscillation)
            x_expr = f"{base_x}+20*cos(PI*(t-{s:.2f})/0.3)*max(0,1-((t-{s:.2f})/0.3))"

        # Exit animation position modifier
        exit_anim = emo.exit_animation
        if exit_anim == 'fly_off':
            # Fly off to the right at the end
            e = emo.end
            fly_dur = 0.2
            x_expr = f"if(gt(t,{e - fly_dur:.2f}),{base_x}+500*(t-{e - fly_dur:.2f})/{fly_dur:.2f},{x_expr})"

        return x_expr, y_expr

    def _build_emoji_scale(self, emo: EmojiOverlay) -> tuple:
        """Build scale expressions for entry animation + scale pulse."""
        w, h = emo.width, emo.height
        s = emo.start
        dur = max(0.1, emo.end - emo.start)

        entry = emo.entry_animation

        if entry == 'pop_scale' or entry == 'bounce_in':
            # Pop: scale from 0→1.2→1.0 in 0.3s
            pop_dur = 0.3
            # At t-s=0: scale=0, at t-s=pop_dur/2: scale=1.2, at t-s=pop_dur: scale=1.0
            scale_expr = (
                f"if(lt(t-{s:.2f},{pop_dur/2:.2f}),"
                f"2.4*(t-{s:.2f})/{pop_dur:.2f},"  # 0→1.2
                f"if(lt(t-{s:.2f},{pop_dur:.2f}),"
                f"1.2-0.4*(t-{s:.2f}-{pop_dur/2:.2f})/{pop_dur/2:.2f},"  # 1.2→0.8→1.0
                f"1))"
            )
            if emo.scale_pulse:
                # Add gentle pulse: ±5%
                scale_expr = f"({scale_expr})*(1+0.05*sin(4*PI*(t-{s:.2f})/{dur:.2f}))"

            w_expr = f"trunc({w}*({scale_expr})/2)*2"
            h_expr = f"trunc({h}*({scale_expr})/2)*2"
            return w_expr, h_expr

        elif emo.scale_pulse:
            # Just pulse, no entry animation
            scale_expr = f"1+0.05*sin(4*PI*(t-{s:.2f})/{dur:.2f})"
            w_expr = f"trunc({w}*({scale_expr})/2)*2"
            h_expr = f"trunc({h}*({scale_expr})/2)*2"
            return w_expr, h_expr

        return str(w), str(h)

    def build_ffmpeg_drawtext_filters(self, overlays: List[EmojiOverlay],
                                       input_label: str) -> tuple:
        """
        DEPRECATED: drawtext cannot render color emojis.
        Kept for API compatibility — returns empty filters.
        Use build_ffmpeg_overlay_filters() instead.
        """
        return [], input_label

    def cleanup(self):
        """Remove any temporary files"""
        import shutil
        if os.path.exists(self.output_dir):
            shutil.rmtree(self.output_dir, ignore_errors=True)
