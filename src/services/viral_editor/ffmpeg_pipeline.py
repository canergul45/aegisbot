# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
FFmpeg Pipeline Builder — Single-Pass Render Architecture

Constructs ONE massive FFmpeg filtergraph that handles:
  - 9:16 cropping with smooth panning
  - Dynamic zoom
  - Color grading (eq)
  - Privacy blur regions
  - .ASS subtitle burn-in
  - Audio: sidechain + loudnorm
  - Silence removal via segment selection

All in a SINGLE re-encode pass — zero quality loss from multi-pass.
"""

import subprocess
import json
import os
from typing import List, Tuple, Optional
from .visual_engineer import VisualEngineer, CropWindow, BlurRegion
from .audio_engineer import AudioEngineer, get_eq_filter, db_to_volume
from .emoji_overlay import EmojiOverlay, EmojiOverlayEngine
from .gemini_analyzer import VisualEffect


class FFmpegPipeline:
    """
    Builds and executes the single-pass FFmpeg command.

    Architecture:
      Input → [trim segments] → [crop+zoom] → [eq color] → [blur] → [ASS subs] → Output
                                                                         ↑
                                                              [audio: sidechain+loudnorm]
    """

    def __init__(self, source_path: str, output_path: str,
                 output_width: int = 1080, output_height: int = 1920):
        self.source = source_path
        self.output = output_path
        self.out_w = output_width
        self.out_h = output_height

    def build_and_execute(self,
                          visual: VisualEngineer,
                          audio: AudioEngineer,
                          keep_segments: Optional[List[Tuple[float, float]]] = None,
                          hook_segments: Optional[List[Tuple[float, float]]] = None,
                          ass_path: Optional[str] = None,
                          music_path: Optional[str] = None,
                          music_volume: float = 0.15,
                          color_contrast: float = 1.10,
                          color_saturation: float = 1.15,
                          enable_blur: bool = False,
                          emoji_overlays: Optional[List[EmojiOverlay]] = None,
                          sfx_path: Optional[str] = None,
                          sfx_volume: float = 0.5,
                          narration_path: Optional[str] = None,
                          narration_volume: float = 1.0,
                          original_audio_volume: float = 0.15,
                          zoom_segments: Optional[list] = None,
                          visual_effects: Optional[List[VisualEffect]] = None,
                          crf: int = 18,
                          preset: str = 'medium',
                          # v18 additions
                          color_grade_filter: Optional[str] = None,
                          hook_text_filter: Optional[str] = None,
                          moment_text_filters: Optional[List[str]] = None,
                          evasion_params=None,
                          enable_capcut_signature: bool = False,
                          eq_preset: Optional[str] = None,
                          narration_db: float = -6.0,
                          original_audio_db: float = -18.0,
                          music_db: float = -14.0,
                          sfx_db: float = -14.0,
                          watermark_path: Optional[str] = None,
                          ) -> str:
        """
        Build the complete FFmpeg command and execute.

        Strategy:
          If hook_segments: reorder video temporally (hook first)
          If keep_segments: remove silence (jump cuts)
          Then apply: crop → zoom → color → blur → subs
        """
        print("\n  🔧 Building FFmpeg single-pass pipeline...")

        # Determine segment ordering
        if hook_segments:
            segments = hook_segments
            print(f"  ✓ Hook reorder: {len(segments)} segments")
        elif keep_segments:
            segments = keep_segments
            print(f"  ✓ Jump cuts: keeping {len(segments)} speech segments")
        else:
            segments = [(0.0, audio.profile.duration if audio.profile else 999999)]

        # ─── BUILD FILTER COMPLEX ─────────────────────────────────
        filter_parts = []
        v_labels = []
        a_labels = []

        # Step 1: Trim + select segments
        for i, (start, end) in enumerate(segments):
            # Video trim
            filter_parts.append(
                f"[0:v]trim=start={start:.3f}:end={end:.3f},"
                f"setpts=PTS-STARTPTS[v{i}]"
            )
            # Audio trim
            filter_parts.append(
                f"[0:a]atrim=start={start:.3f}:end={end:.3f},"
                f"asetpts=PTS-STARTPTS[a{i}]"
            )
            v_labels.append(f"[v{i}]")
            a_labels.append(f"[a{i}]")

        # Step 2: Concat segments
        n_seg = len(segments)
        if n_seg > 1:
            concat_in = ''.join(f'{v}{a}' for v, a in zip(v_labels, a_labels))
            filter_parts.append(
                f"{concat_in}concat=n={n_seg}:v=1:a=1[vconcat][aconcat]"
            )
            current_v = "[vconcat]"
            current_a = "[aconcat]"
        else:
            current_v = v_labels[0]
            current_a = a_labels[0]

        # Step 3: Crop to 9:16
        # Use center crop as base (smart crop data applied via x/y)
        crop_x = (visual.src_w - visual.crop_w) // 2
        crop_y = (visual.src_h - visual.crop_h) // 2

        # If we have crop keyframes, use the average position
        if visual.crop_keyframes:
            avg_x = int(sum(kf.x for kf in visual.crop_keyframes) / len(visual.crop_keyframes))
            crop_x = avg_x

        filter_parts.append(
            f"{current_v}crop={visual.crop_w}:{visual.crop_h}:{crop_x}:{crop_y},"
            f"scale={self.out_w}:{self.out_h}:flags=lanczos[vcropped]"
        )
        current_v = "[vcropped]"

        # Step 3b: Dynamic zoom on important moments (from Gemini segments)
        if zoom_segments:
            # Build expression: zoom = 1.0 normally, higher during important moments
            # Use between(t, start, end) to activate zoom per-segment
            # Smooth ramp in/out over 0.3s for cinematic transitions
            zoom_expr_parts = []
            for zs in zoom_segments:
                z = zs.get('zoom', 1.0)
                if z > 1.02:
                    s, e = zs.get('start', 0), zs.get('end', 0)
                    ramp = 0.3  # seconds for smooth transition
                    zoom_expr_parts.append(
                        f"between(t\\,{s:.2f}\\,{e:.2f})*{z:.3f}"
                        f"*min(1\\,(t-{s:.2f})/{ramp})"
                        f"*min(1\\,({e:.2f}-t)/{ramp})"
                    )

            if zoom_expr_parts:
                # Build zoom expression: max of all zoom zones, minimum 1.0
                zoom_expr = '+'.join(zoom_expr_parts)
                # Full expression: if any zone active, use its zoom, else 1.0
                z_expr = f"max(1\\,{zoom_expr})"
                # Scale up by zoom factor, then crop back to output size
                # eval=frame required so 't' variable is available per-frame
                filter_parts.append(
                    f"{current_v}scale='trunc(iw*({z_expr})/2)*2':'trunc(ih*({z_expr})/2)*2':flags=lanczos:eval=frame,"
                    f"crop={self.out_w}:{self.out_h}[vzoomed]"
                )
                current_v = "[vzoomed]"
                print(f"  🔍 Dynamic zoom: {len(zoom_expr_parts)} zoom zones applied")

        # Step 4: Color grading
        filter_parts.append(
            f"{current_v}eq=contrast={color_contrast}:saturation={color_saturation}:"
            f"brightness=0.02[vcolor]"
        )
        current_v = "[vcolor]"

        # Step 4a: Sharpness — ultra-clear 1080p (unsharp mask)
        filter_parts.append(
            f"{current_v}unsharp=5:5:0.8:5:5:0.4[vsharp]"
        )
        current_v = "[vsharp]"

        # Step 4b: v18 — Premium color grading (LUT-style)
        if color_grade_filter:
            filter_parts.append(
                f"{current_v}{color_grade_filter}[vcgrade]"
            )
            current_v = "[vcgrade]"

        # Step 4c: v18 — Fingerprint evasion video filters
        if evasion_params:
            ev_parts = []
            cnx = evasion_params.crop_nudge_x
            cny = evasion_params.crop_nudge_y
            if cnx > 0 or cny > 0:
                ev_parts.append(
                    f"crop=iw-{cnx*2}:ih-{cny*2}:{cnx}:{cny},"
                    f"scale={self.out_w}:{self.out_h}:flags=lanczos"
                )
            if abs(evasion_params.brightness_nudge) > 0.001:
                ev_parts.append(
                    f"eq=brightness={evasion_params.brightness_nudge:.4f}"
                )
            if ev_parts:
                ev_filter = ','.join(ev_parts)
                filter_parts.append(
                    f"{current_v}{ev_filter}[vevade]"
                )
                current_v = "[vevade]"

        # Step 4: AI-directed visual effects (shake, flash, glow, color_shift, etc.)
        if visual_effects:
            vfx_filters, current_v = self._build_visual_effects(
                visual_effects, current_v
            )
            filter_parts.extend(vfx_filters)

        # Step 5: Privacy blur (if enabled and regions exist)
        if enable_blur and visual.blur_regions:
            blur_filter = self._build_blur_filter(
                visual.blur_regions, current_v,
                visual.crop_w, visual.crop_h, crop_x, crop_y
            )
            if blur_filter:
                filter_parts.append(blur_filter)
                current_v = "[vblurred]"

        # Step 5b: Watermark — deferred (filter added after input index is known)
        watermark_input_idx = None

        # Step 6: Subtitles (.ASS burn-in)
        if ass_path and os.path.exists(ass_path):
            # Escape path for FFmpeg on Windows.
            # Use forward slashes, escape ONLY the drive-letter colon with \:
            # (single backslash = FFmpeg escape for literal colon in option value)
            safe_path = ass_path.replace('\\', '/').replace(':', '\\:')
            filter_parts.append(
                f"{current_v}ass='{safe_path}'[vsub]"
            )
            current_v = "[vsub]"

        # Step 6a: v18 — Hook text overlay
        if hook_text_filter:
            filter_parts.append(
                f"{current_v}{hook_text_filter}[vhooktxt]"
            )
            current_v = "[vhooktxt]"

        # Step 6b: v18 — Moment text overlays
        if moment_text_filters:
            for mt_idx, mt_filter in enumerate(moment_text_filters):
                out_label = f"[vmtxt{mt_idx}]"
                filter_parts.append(
                    f"{current_v}{mt_filter}{out_label}"
                )
                current_v = out_label

        # Track additional input files and their indices
        extra_inputs = []
        input_idx = 1  # 0 is source video
        if music_path and os.path.exists(music_path):
            input_idx += 1  # music takes input slot 1

        # Step 6b: Emoji overlays (PNG overlay method — color emojis)
        emoji_input_paths = []
        if emoji_overlays:
            emoji_engine = EmojiOverlayEngine()
            # Render emojis to PNG files
            emoji_overlays = emoji_engine.render_all_emojis(emoji_overlays)
            if emoji_overlays:
                # Build overlay filters — emoji PNGs will be added as extra inputs
                emoji_base_idx = input_idx
                emoji_filters, current_v, emoji_input_paths = emoji_engine.build_ffmpeg_overlay_filters(
                    emoji_overlays, current_v, emoji_base_idx
                )
                filter_parts.extend(emoji_filters)
                input_idx += len(emoji_input_paths)

        # Step 6c: Watermark overlay (just above subtitles, centered)
        if watermark_path and os.path.exists(watermark_path):
            watermark_input_idx = input_idx
            extra_inputs.append(watermark_path)
            input_idx += 1
            # Position: horizontally centered, just above subtitle zone
            # Subtitles occupy ~bottom 20% of canvas. Place watermark at ~68% from top.
            wm_y = int(self.out_h * 0.68)
            # loop=-1 makes the still PNG last for the entire video duration
            # colorchannelmixer aa=1.8 boosts alpha channel → watermark ~10% more visible
            filter_parts.append(
                f"[{watermark_input_idx}:v]loop=loop=-1:size=1,"
                f"colorchannelmixer=aa=1.8[wmlooped]"
            )
            filter_parts.append(
                f"{current_v}[wmlooped]overlay=(main_w-overlay_w)/2:{wm_y}:"
                f"eof_action=pass:format=auto[vwmark]"
            )
            current_v = "[vwmark]"
            print(f"  🏷️  Watermark overlay: centered at y={wm_y}")

        # Step 7: Audio processing
        # Determine SFX input index
        sfx_input_idx = None
        if sfx_path and os.path.exists(sfx_path):
            sfx_input_idx = input_idx
            extra_inputs.append(sfx_path)
            input_idx += 1

        # Narration input index
        narration_input_idx = None
        if narration_path and os.path.exists(narration_path):
            narration_input_idx = input_idx
            extra_inputs.append(narration_path)
            input_idx += 1

        # ── AUDIO MIXING STRATEGY ────────────────────────────────
        # Two modes: (A) With narration, (B) Without narration

        if narration_input_idx is not None:
            # ═══ MODE A: NARRATION + optional music ═══════════════
            # v18: Use dB-based golden ratio levels
            narr_vol = db_to_volume(narration_db)
            orig_vol = db_to_volume(original_audio_db)
            mus_vol = db_to_volume(music_db)
            sfx_vol_db = db_to_volume(sfx_db)

            # A1: Lower original audio with golden ratio dB
            filter_parts.append(
                f"{current_a}volume={orig_vol:.4f}[aorigquiet]"
            )
            current_a = "[aorigquiet]"

            # A2: Prepare background music (loop to fill ENTIRE video — no early fade-out)
            #     Music plays continuously even after narration ends.
            #     Only a very short 0.5s fade-out at the absolute last moment.
            if music_path and os.path.exists(music_path):
                video_dur = audio.profile.duration if audio.profile else 30
                fade_out_start = max(0, video_dur - 0.5)
                filter_parts.append(
                    f"[1:a]aloop=loop=-1:size=2e+09,"
                    f"atrim=duration={video_dur:.2f},"
                    f"afade=t=in:st=0:d=2,"
                    f"afade=t=out:st={fade_out_start:.2f}:d=0.5,"
                    f"volume={mus_vol:.4f}[amusic]"
                )
                # Mix quiet original + music
                filter_parts.append(
                    f"[aorigquiet][amusic]amix=inputs=2:duration=first:"
                    f"dropout_transition=2[abgmix]"
                )
                current_a = "[abgmix]"

            # A3: Mix SFX
            if sfx_input_idx is not None:
                filter_parts.append(
                    f"[{sfx_input_idx}:a]volume={sfx_vol_db:.4f}[sfxvol]"
                )
                filter_parts.append(
                    f"{current_a}[sfxvol]amix=inputs=2:duration=first:"
                    f"dropout_transition=2[asfxmix]"
                )
                current_a = "[asfxmix]"

            # A4: Narration sidechain — ducks BG+music when voice speaks
            #     v18: EQ preset applied to narration for clarity
            #     CRITICAL: Pad narration to video duration with silence so
            #     sidechaincompress and amix don't truncate the entire audio chain
            #     when narration ends before the video.
            eq_filter_str = ""
            if eq_preset:
                _eq = get_eq_filter(eq_preset)
                if _eq:
                    eq_filter_str = f",{_eq}"

            total_dur = sum(e - s for s, e in segments)
            filter_parts.append(
                f"[{narration_input_idx}:a]aresample=44100,"
                f"volume={narr_vol:.4f}{eq_filter_str},"
                f"apad=whole_dur={total_dur:.3f}[anarr]"
            )
            filter_parts.append(
                f"[anarr]asplit=2[anarr_sc][anarr_mix]"
            )
            filter_parts.append(
                f"{current_a}[anarr_sc]sidechaincompress="
                f"threshold=0.02:ratio=8:attack=15:release=400:"
                f"level_in=1:level_sc=1:knee=4[aducked]"
            )
            filter_parts.append(
                f"[aducked][anarr_mix]amix=inputs=2:duration=first:"
                f"dropout_transition=2[anarrmix]"
            )
            current_a = "[anarrmix]"

            # A5: Final loudness normalization + hard trim to video duration
            filter_parts.append(
                f"{current_a}loudnorm=I=-14:TP=-1.5:LRA=11,"
                f"atrim=duration={total_dur:.3f},asetpts=PTS-STARTPTS[afinal]"
            )
            current_a = "[afinal]"

            # A6: v18 — Evasion audio filters (pitch shift + speed)
            if evasion_params:
                ev_audio = []
                if abs(evasion_params.pitch_shift_cents) > 0:
                    # asetrate changes perceived pitch without changing speed
                    cents = evasion_params.pitch_shift_cents
                    rate_factor = 2 ** (cents / 1200.0)
                    new_rate = int(44100 * rate_factor)
                    ev_audio.append(f"asetrate={new_rate},aresample=44100")
                if abs(evasion_params.speed_factor - 1.0) > 0.001:
                    ev_audio.append(f"atempo={evasion_params.speed_factor:.4f}")
                if ev_audio:
                    ev_a_str = ','.join(ev_audio)
                    filter_parts.append(
                        f"{current_a}{ev_a_str}[aevade]"
                    )
                    current_a = "[aevade]"
                # Apply speed variation to video as well
                if abs(evasion_params.speed_factor - 1.0) > 0.001:
                    spd = evasion_params.speed_factor
                    filter_parts.append(
                        f"{current_v}setpts={1/spd:.6f}*PTS[vspeed]"
                    )
                    current_v = "[vspeed]"

        else:
            # ═══ MODE B: NO NARRATION ═════════════════════════════
            # Standard: music sidechain under speech + loudnorm

            if music_path and os.path.exists(music_path):
                audio_filter = audio.build_audio_filter(
                    music_path=music_path,
                    music_volume=music_volume
                )
                af_str = audio_filter['filter_complex'].replace('[0:a]', current_a)
                filter_parts.append(af_str)
                current_a = audio_filter['output_mapping']
            else:
                filter_parts.append(
                    f"{current_a}loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
                )
                current_a = "[aout]"

            # Mix SFX
            if sfx_input_idx is not None:
                filter_parts.append(
                    f"[{sfx_input_idx}:a]volume={sfx_volume}[sfxvol]"
                )
                filter_parts.append(
                    f"{current_a}[sfxvol]amix=inputs=2:duration=first:"
                    f"dropout_transition=2[amixed]"
                )
                current_a = "[amixed]"

            # v18 — Evasion audio/video filters (Mode B)
            if evasion_params:
                ev_audio = []
                if abs(evasion_params.pitch_shift_cents) > 0:
                    cents = evasion_params.pitch_shift_cents
                    rate_factor = 2 ** (cents / 1200.0)
                    new_rate = int(44100 * rate_factor)
                    ev_audio.append(f"asetrate={new_rate},aresample=44100")
                if abs(evasion_params.speed_factor - 1.0) > 0.001:
                    ev_audio.append(f"atempo={evasion_params.speed_factor:.4f}")
                if ev_audio:
                    ev_a_str = ','.join(ev_audio)
                    filter_parts.append(
                        f"{current_a}{ev_a_str}[aevade_b]"
                    )
                    current_a = "[aevade_b]"
                if abs(evasion_params.speed_factor - 1.0) > 0.001:
                    spd = evasion_params.speed_factor
                    filter_parts.append(
                        f"{current_v}setpts={1/spd:.6f}*PTS[vspeed_b]"
                    )
                    current_v = "[vspeed_b]"

        # ─── ASSEMBLE COMMAND ─────────────────────────────────────
        filter_complex = ";\n".join(filter_parts)

        cmd = ['ffmpeg', '-y']

        # Input 0: source video
        cmd.extend(['-i', self.source])

        # Input 1: music (if provided)
        if music_path and os.path.exists(music_path):
            cmd.extend(['-i', music_path])

        # Emoji PNG inputs (one per emoji overlay)
        for emoji_path in emoji_input_paths:
            cmd.extend(['-i', emoji_path])

        # Additional inputs: SFX, narration
        for extra_path in extra_inputs:
            cmd.extend(['-i', extra_path])

        # Write filter to a script file (avoids Unicode/quoting issues)
        filter_script = os.path.join(
            os.path.dirname(os.path.abspath(self.output)),
            'last_filter.txt'
        )
        os.makedirs(os.path.dirname(filter_script), exist_ok=True)
        with open(filter_script, 'w', encoding='utf-8') as f:
            f.write(filter_complex)

        cmd.extend(['-filter_complex_script', filter_script])

        # Map outputs — explicit duration control via atrim in filter graph
        # (no -shortest: it incorrectly truncates to shortest INPUT, not filter output)
        cmd.extend(['-map', current_v, '-map', current_a])

        # Encoding settings
        if enable_capcut_signature:
            from .capcut_signature import get_capcut_encoding_args, get_capcut_metadata_args
            enc_args = get_capcut_encoding_args(crf=crf)
            cmd.extend(enc_args)
            meta_args = get_capcut_metadata_args()
            cmd.extend(meta_args)
            print(f"  🎭 CapCut signature encoding applied")
        else:
            cmd.extend([
                '-c:v', 'libx264',
                '-preset', preset,
                '-crf', str(crf),
                '-tune', 'film',
                '-pix_fmt', 'yuv420p',
                '-c:a', 'aac',
                '-b:a', '192k',
                '-ar', '44100',
                '-movflags', '+faststart',
            ])

        # v18: Evasion GOP
        if evasion_params and evasion_params.gop_size:
            cmd.extend(['-g', str(evasion_params.gop_size)])

        cmd.append(self.output)

        # ─── EXECUTE ──────────────────────────────────────────────
        print(f"\n  🚀 Rendering...")
        print(f"  📁 Output: {self.output}")

        # Ensure output directory exists
        os.makedirs(os.path.dirname(os.path.abspath(self.output)), exist_ok=True)

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=3600  # 1 hour timeout
            )

            if result.returncode != 0:
                print(f"\n  ❌ FFmpeg error:")
                # Print last 20 lines of stderr
                err_lines = result.stderr.strip().split('\n')
                for line in err_lines[-20:]:
                    print(f"     {line}")
                raise RuntimeError(f"FFmpeg exited with code {result.returncode}")

            # Get output file info
            size_mb = os.path.getsize(self.output) / (1024 * 1024)
            out_dur = self._get_duration(self.output)
            print(f"  ✅ Render complete!")
            print(f"  💾 Size: {size_mb:.1f} MB")
            print(f"  ⏱️  Duration: {out_dur:.1f}s")

            return self.output

        except subprocess.TimeoutExpired:
            print("  ❌ FFmpeg timed out (>1 hour)")
            raise

    def _build_visual_effects(self, effects: List[VisualEffect],
                               input_label: str) -> tuple:
        """
        Build FFmpeg filters for AI-directed visual effects.
        
        Supports: zoom_in, zoom_out, zoom_pulse, shake, 
                  flash_white, flash_black, color_shift, reveal_glow
        
        Returns: (filter_parts_list, final_output_label)
        """
        filter_parts = []
        current_v = input_label
        vfx_idx = 0

        # Group effects by type for efficient filter building
        zoom_effects = []
        shake_effects = []
        flash_effects = []
        glow_effects = []
        color_shift_effects = []

        for vfx in effects:
            t = vfx.effect_type.lower()
            if t in ('zoom_in', 'zoom_out', 'zoom_pulse'):
                zoom_effects.append(vfx)
            elif t == 'shake':
                shake_effects.append(vfx)
            elif t in ('flash_white', 'flash_black'):
                flash_effects.append(vfx)
            elif t == 'reveal_glow':
                glow_effects.append(vfx)
            elif t == 'color_shift':
                color_shift_effects.append(vfx)
            # vignette effects silently ignored (disabled)

        # ── ZOOM EFFECTS (combined into one scale+crop filter) ────
        if zoom_effects:
            zoom_expr_parts = []
            for vfx in zoom_effects:
                s, e = vfx.start, vfx.end
                p = vfx.params
                dur = max(0.1, e - s)
                ramp = 0.3  # smooth ramp in/out seconds

                if vfx.effect_type == 'zoom_in':
                    z_start = float(p.get('zoom_start', 1.0))
                    z_end = float(p.get('zoom_end', 1.20))
                    # Linear interpolation with smooth ramp
                    progress = f"((t-{s:.2f})/{dur:.2f})"
                    zoom_expr_parts.append(
                        f"between(t\\,{s:.2f}\\,{e:.2f})*"
                        f"({z_start:.3f}+({z_end:.3f}-{z_start:.3f})*{progress})"
                        f"*min(1\\,(t-{s:.2f})/{ramp})"
                        f"*min(1\\,({e:.2f}-t)/{ramp})"
                    )
                elif vfx.effect_type == 'zoom_out':
                    z_start = float(p.get('zoom_start', 1.20))
                    z_end = float(p.get('zoom_end', 1.0))
                    progress = f"((t-{s:.2f})/{dur:.2f})"
                    zoom_expr_parts.append(
                        f"between(t\\,{s:.2f}\\,{e:.2f})*"
                        f"({z_start:.3f}+({z_end:.3f}-{z_start:.3f})*{progress})"
                        f"*min(1\\,(t-{s:.2f})/{ramp})"
                        f"*min(1\\,({e:.2f}-t)/{ramp})"
                    )
                elif vfx.effect_type == 'zoom_pulse':
                    z_peak = float(p.get('zoom_peak', 1.15))
                    # Pulse: sin curve for smooth in-out
                    zoom_expr_parts.append(
                        f"between(t\\,{s:.2f}\\,{e:.2f})*"
                        f"(1+({z_peak:.3f}-1)*sin(PI*(t-{s:.2f})/{dur:.2f}))"
                    )

            if zoom_expr_parts:
                z_expr = '+'.join(zoom_expr_parts)
                full_z = f"max(1\\,{z_expr})"
                out = f"[vfx_zoom]"
                filter_parts.append(
                    f"{current_v}scale='trunc(iw*({full_z})/2)*2':"
                    f"'trunc(ih*({full_z})/2)*2':flags=lanczos:eval=frame,"
                    f"crop={self.out_w}:{self.out_h}{out}"
                )
                current_v = out
                print(f"  🔍 VFX zoom: {len(zoom_effects)} effects")

        # ── SHAKE EFFECTS (random X/Y offset using geq or crop) ───
        if shake_effects:
            shake_expr_parts = []
            for vfx in shake_effects:
                s, e = vfx.start, vfx.end
                intensity = int(vfx.params.get('intensity', 3))
                # Use between() to activate shake, random seed via sin
                shake_expr_parts.append(
                    f"between(t\\,{s:.2f}\\,{e:.2f})*{intensity}"
                )

            shake_amp = '+'.join(shake_expr_parts)
            # Apply shake via crop with small random offset using sin/cos
            # Note: crop evaluates t-expressions per-frame by default (no eval= needed)
            out = f"[vfx_shake]"
            filter_parts.append(
                f"{current_v}pad=iw+20:ih+20:10:10:black,"
                f"crop={self.out_w}:{self.out_h}:"
                f"'10+({shake_amp})*sin(t*50)':'10+({shake_amp})*cos(t*37)'"
                f"{out}"
            )
            current_v = out
            print(f"  📳 VFX shake: {len(shake_effects)} effects")

        # ── FLASH EFFECTS (brightness spike) ──────────────────────
        if flash_effects:
            flash_expr_parts = []
            for vfx in flash_effects:
                s, e = vfx.start, vfx.end
                if vfx.effect_type == 'flash_white':
                    # Brightness spike: 0 normally, 1.0 at flash peak, fade out
                    dur = max(0.05, e - s)
                    # Triangle: ramp up in first half, ramp down in second half
                    flash_expr_parts.append(
                        f"between(t\\,{s:.2f}\\,{e:.2f})*"
                        f"(1-abs(2*(t-{s:.2f})/{dur:.2f}-1))*0.8"
                    )
                elif vfx.effect_type == 'flash_black':
                    dur = max(0.05, e - s)
                    flash_expr_parts.append(
                        f"between(t\\,{s:.2f}\\,{e:.2f})*"
                        f"(1-abs(2*(t-{s:.2f})/{dur:.2f}-1))*(-0.8)"
                    )

            if flash_expr_parts:
                br_expr = '+'.join(flash_expr_parts)
                out = f"[vfx_flash]"
                filter_parts.append(
                    f"{current_v}eq=brightness='{br_expr}':eval=frame{out}"
                )
                current_v = out
                print(f"  ⚡ VFX flash: {len(flash_effects)} effects")

        # ── VIGNETTE EFFECTS — DISABLED (user preference) ─────────
        # Vignette filters completely removed per user request.

        # ── REVEAL GLOW EFFECTS — DISABLED (causes blur artifact) ─────
        # Glow/unsharp effects permanently disabled per user request.
        # if glow_effects: ...

        # ── COLOR SHIFT EFFECTS (warm/cool temperature via colorbalance) ─
        if color_shift_effects:
            # Build colorbalance enable expression for each color shift window
            # warmth > 0 = warm (add red/yellow to highlights), < 0 = cool (add blue)
            for cs_idx, vfx in enumerate(color_shift_effects):
                s, e = vfx.start, vfx.end
                warmth = float(vfx.params.get('warmth', 0))
                if abs(warmth) < 1:
                    continue
                # Normalize warmth to -1.0 .. +1.0 range (input is -30..+30)
                w_norm = max(-1.0, min(1.0, warmth / 30.0))
                # Warm: increase red shadows/midtones, decrease blue
                # Cool: increase blue shadows/midtones, decrease red
                rs = f"{w_norm * 0.15:.3f}"
                bs = f"{-w_norm * 0.15:.3f}"
                rm = f"{w_norm * 0.10:.3f}"
                bm = f"{-w_norm * 0.10:.3f}"
                out = f"[vfx_cs{cs_idx}]"
                filter_parts.append(
                    f"{current_v}colorbalance="
                    f"rs={rs}:bs={bs}:rm={rm}:bm={bm}:"
                    f"enable='between(t,{s:.2f},{e:.2f})'{out}"
                )
                current_v = out
            if color_shift_effects:
                print(f"  🎨 VFX color shift: {len(color_shift_effects)} effects")

        total = len(zoom_effects) + len(shake_effects) + len(flash_effects) + len(glow_effects) + len(color_shift_effects)
        if total > 0:
            print(f"  ✨ Total visual effects: {total}")

        return filter_parts, current_v

    def _build_blur_filter(self, regions: List[BlurRegion],
                           input_label: str,
                           crop_w: int, crop_h: int,
                           crop_offset_x: int, crop_offset_y: int) -> Optional[str]:
        """Build blur overlay filter for privacy regions"""
        # Simplified: apply a static blur box for each region
        # In production, this would use enable='between(t,start,end)'
        if not regions:
            return None

        filters = []
        current = input_label
        for i, r in enumerate(regions):
            # Adjust coordinates relative to crop
            rx = r.x - crop_offset_x
            ry = r.y - crop_offset_y

            # Skip if outside crop window
            if rx + r.w < 0 or ry + r.h < 0 or rx > crop_w or ry > crop_h:
                continue

            rx = max(0, rx)
            ry = max(0, ry)

            out_label = f"[vblur{i}]" if i < len(regions) - 1 else "[vblurred]"

            filters.append(
                f"{current}drawbox=x={rx}:y={ry}:w={r.w}:h={r.h}:"
                f"t=fill:color=black@0.7:"
                f"enable='between(t,{r.start},{r.end})'{out_label}"
            )
            current = out_label

        return ";\n".join(filters) if filters else None

    @staticmethod
    def _get_duration(path: str) -> float:
        result = subprocess.run([
            'ffprobe', '-v', 'quiet',
            '-show_entries', 'format=duration',
            '-of', 'json', path
        ], capture_output=True, text=True)
        data = json.loads(result.stdout)
        return float(data['format']['duration'])

    def get_command_preview(self) -> str:
        """Return the last generated command for debugging"""
        debug_path = os.path.join(
            os.path.dirname(os.path.abspath(self.output)),
            'last_filter.txt'
        )
        if os.path.exists(debug_path):
            with open(debug_path) as f:
                return f.read()
        return "No command generated yet"
