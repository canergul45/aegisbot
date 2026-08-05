# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Fingerprint Evasion Engine — Content ID Dodge System

Generates deterministic per-video evasion parameters to avoid
platform content fingerprinting (YouTube Content ID, TikTok, etc.).

Techniques:
  1. Crop nudge      : 1-4px random crop offset (invisible to viewer)
  2. Pitch shift     : ±50 cents audio pitch (imperceptible)
  3. Brightness nudge: ±0.03 brightness (invisible)
  4. Speed variation  : 0.97x-1.03x (unnoticeable)
  5. GOP variation    : Non-standard GOP length
  6. Dummy atom append: Random bytes in MP4 moov atom (file hash change)

All parameters are derived from a hash of the input filename,
making them deterministic (same input → same evasion) but unique
per file.
"""

import hashlib
import os
import struct
from dataclasses import dataclass
from typing import Optional


@dataclass
class EvasionParams:
    """Per-video evasion parameters."""
    crop_nudge_x: int = 0          # pixels (0-4)
    crop_nudge_y: int = 0          # pixels (0-4)
    pitch_shift_cents: int = 0     # -50 to +50
    brightness_nudge: float = 0.0  # -0.03 to +0.03
    speed_factor: float = 1.0      # 0.97 to 1.03
    gop_size: int = 250            # non-standard GOP
    dummy_atom_size: int = 0       # bytes to append


def generate_evasion_params(input_path: str,
                             apply_crop_nudge: bool = True,
                             apply_pitch_shift: bool = True,
                             apply_brightness_nudge: bool = True,
                             apply_speed_variation: bool = True) -> EvasionParams:
    """
    Generate deterministic evasion parameters from input file hash.

    Args:
        input_path: Path to the source video file.
        apply_*: Enable/disable individual evasion techniques.

    Returns:
        EvasionParams with all computed values.
    """
    # Deterministic seed from filename + file size
    seed_str = os.path.basename(input_path)
    try:
        seed_str += str(os.path.getsize(input_path))
    except OSError:
        pass

    h = hashlib.sha256(seed_str.encode('utf-8')).digest()

    # Extract pseudo-random values from hash bytes
    params = EvasionParams()

    if apply_crop_nudge:
        params.crop_nudge_x = (h[0] % 4) + 1   # 1-4 pixels
        params.crop_nudge_y = (h[1] % 4) + 1   # 1-4 pixels

    if apply_pitch_shift:
        # DISABLED: Pitch shift on mixed audio distorts TTS narration voice.
        # asetrate+aresample applied to the ENTIRE mix makes voice sound warped/slowed.
        # Other evasion methods (crop, brightness, GOP, dummy atom) are sufficient.
        params.pitch_shift_cents = 0

    if apply_brightness_nudge:
        # Map byte 3 to range -0.03..+0.03
        params.brightness_nudge = ((h[3] % 61) - 30) / 1000.0

    if apply_speed_variation:
        # DISABLED: Speed variation causes video/audio desync with narration+subtitles
        # The setpts + atempo combo makes video longer/shorter, breaking subtitle timing
        params.speed_factor = 1.0  # Keep original speed

    # GOP: non-standard (200-300)
    params.gop_size = 200 + (h[5] % 101)

    # Dummy atom: 64-512 bytes
    params.dummy_atom_size = 64 + (h[6] % 449)

    return params


def apply_evasion_to_ffmpeg_args(params: EvasionParams,
                                   video_filters: list,
                                   audio_filters: list,
                                   output_args: list):
    """
    Apply evasion parameters to FFmpeg command components.

    Modifies the lists in-place.

    Args:
        params: EvasionParams from generate_evasion_params().
        video_filters: List of video filter strings (appended to).
        audio_filters: List of audio filter chain parts (appended to).
        output_args: FFmpeg output arguments (modified for GOP, etc.).
    """
    # Crop nudge — add tiny pad+crop to shift pixels
    if params.crop_nudge_x > 0 or params.crop_nudge_y > 0:
        nx, ny = params.crop_nudge_x, params.crop_nudge_y
        video_filters.append(
            f"pad=iw+{nx*2}:ih+{ny*2}:{nx}:{ny}:black,"
            f"crop=iw-{nx*2}:ih-{ny*2}:{nx}:{ny}"
        )

    # Brightness nudge
    if abs(params.brightness_nudge) > 0.001:
        video_filters.append(
            f"eq=brightness={params.brightness_nudge:.4f}"
        )

    # Speed variation
    if abs(params.speed_factor - 1.0) > 0.001:
        sf = params.speed_factor
        # PTS adjustment for video speed
        video_filters.append(f"setpts={1.0/sf:.6f}*PTS")
        # Audio tempo adjustment
        audio_filters.append(f"atempo={sf:.6f}")

    # Pitch shift (via asetrate + aresample)
    if abs(params.pitch_shift_cents) > 0:
        # cents to ratio: 2^(cents/1200)
        ratio = 2.0 ** (params.pitch_shift_cents / 1200.0)
        # Shift pitch without changing speed:
        # asetrate changes the declared sample rate (pitch shifts)
        # aresample brings it back to target rate (corrects speed)
        audio_filters.append(f"asetrate=44100*{ratio:.6f},aresample=44100")

    # GOP variation
    output_args.extend(['-g', str(params.gop_size)])


def append_dummy_atom(output_path: str, size: int = 256):
    """
    Append a dummy 'free' atom to the MP4 file to change file hash.

    This is a standard MP4 atom type ('free') that players ignore.
    Changes the overall file hash without affecting playback.

    Args:
        output_path: Path to the rendered MP4 file.
        size: Number of random padding bytes (64-512).
    """
    if size <= 0:
        return

    try:
        # Build MP4 'free' atom: 4-byte size (big-endian) + 'free' + padding
        atom_size = size + 8  # 4 bytes size + 4 bytes type + padding
        atom = struct.pack('>I', atom_size)   # big-endian uint32
        atom += b'free'                       # atom type
        # Deterministic "random" padding from hash of file
        file_hash = hashlib.md5(output_path.encode()).digest()
        padding = (file_hash * ((size // 16) + 1))[:size]
        atom += padding

        with open(output_path, 'ab') as f:
            f.write(atom)

        print(f"  🔒 Fingerprint evasion: appended {atom_size}B dummy atom")
    except OSError as e:
        print(f"  ⚠️  Could not append dummy atom: {e}")


def print_evasion_summary(params: EvasionParams):
    """Print a summary of active evasion parameters."""
    print("  🔒 Fingerprint Evasion Parameters:")
    if params.crop_nudge_x or params.crop_nudge_y:
        print(f"     Crop nudge: +{params.crop_nudge_x}px X, +{params.crop_nudge_y}px Y")
    if abs(params.pitch_shift_cents) > 0:
        print(f"     Pitch shift: {params.pitch_shift_cents:+d} cents")
    if abs(params.brightness_nudge) > 0.001:
        print(f"     Brightness: {params.brightness_nudge:+.3f}")
    if abs(params.speed_factor - 1.0) > 0.001:
        print(f"     Speed: {params.speed_factor:.3f}x")
    print(f"     GOP: {params.gop_size}")
    if params.dummy_atom_size > 0:
        print(f"     Dummy atom: {params.dummy_atom_size}B")
