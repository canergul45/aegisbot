# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
CapCut Signature Engine — File Signature Spoofing

Makes FFmpeg-rendered videos look like they were exported from CapCut
by matching CapCut's encoding parameters and metadata.

Techniques:
  1. x264 encoding params that match CapCut's default export
  2. BT.709 color space tags (CapCut standard)
  3. Metadata injection (creation_time, handler_name, etc.)
  4. CapCut project stub generation (draft_content.json)

This helps bypass platform algorithms that may prioritize
content from recognized editing apps.
"""

import json
import os
import time
from typing import List, Optional


# ═══════════════════════════════════════════════════════════════════
#  CAPCUT ENCODING PARAMETERS
# ═══════════════════════════════════════════════════════════════════

# These x264 params mimic CapCut's default MP4 export
CAPCUT_X264_PARAMS = (
    "ref=3:bframes=3:b-adapt=1:b-pyramid=normal:"
    "weightb=1:weightp=2:me=hex:subme=7:trellis=1:"
    "psy=1:psy-rd=1.00:0.00:mixed-ref=1:8x8dct=1:"
    "deblock=0:0:no-fast-pskip=1"
)

# CapCut uses BT.709 color space
CAPCUT_COLOR_ARGS = [
    '-color_primaries', 'bt709',
    '-color_trc', 'bt709',
    '-colorspace', 'bt709',
]

# CapCut-like metadata
CAPCUT_METADATA = {
    'creation_time': None,  # Will be set to current time
    'handler_name': 'VideoHandler',
    'encoder': 'Lavf60.3.100',  # Generic lavf version
    'comment': '',
}


def get_capcut_encoding_args(crf: int = 18, preset: str = 'medium') -> List[str]:
    """
    Return FFmpeg encoding arguments that mimic CapCut's export.

    Args:
        crf: Quality (CapCut typically uses 18-23).
        preset: x264 preset (medium is CapCut default).

    Returns:
        List of FFmpeg command-line arguments.
    """
    args = [
        '-c:v', 'libx264',
        '-crf', str(crf),
        '-preset', preset,
        '-x264-params', CAPCUT_X264_PARAMS,
        '-pix_fmt', 'yuv420p',
        '-movflags', '+faststart',
    ]
    args.extend(CAPCUT_COLOR_ARGS)
    return args


def get_capcut_metadata_args() -> List[str]:
    """
    Return FFmpeg metadata arguments matching CapCut exports.

    Returns:
        List of -metadata key=value arguments.
    """
    now = time.strftime('%Y-%m-%dT%H:%M:%S.000000Z', time.gmtime())

    args = [
        '-metadata', f'creation_time={now}',
        '-metadata:s:v:0', 'handler_name=VideoHandler',
        '-metadata:s:a:0', 'handler_name=SoundHandler',
    ]
    return args


def apply_capcut_signature(output_args: list, crf: int = 18, preset: str = 'medium'):
    """
    Apply CapCut signature to FFmpeg output arguments list.

    Modifies the list in-place by replacing/adding encoding args.

    Args:
        output_args: List of FFmpeg output arguments (modified in-place).
        crf: Quality value.
        preset: x264 speed preset.
    """
    # Remove existing codec/crf/preset args if present
    keys_to_remove = {'-c:v', '-crf', '-preset', '-x264-params',
                      '-pix_fmt', '-movflags', '-color_primaries',
                      '-color_trc', '-colorspace'}

    i = 0
    while i < len(output_args):
        if output_args[i] in keys_to_remove:
            # Remove key and its value
            output_args.pop(i)
            if i < len(output_args) and not output_args[i].startswith('-'):
                output_args.pop(i)
        else:
            i += 1

    # Add CapCut encoding args
    output_args.extend(get_capcut_encoding_args(crf, preset))
    output_args.extend(get_capcut_metadata_args())


def generate_capcut_project_stub(video_path: str,
                                   output_dir: str = 'output/final',
                                   duration_sec: float = 0.0,
                                   width: int = 1080,
                                   height: int = 1920) -> str:
    """
    Generate a minimal CapCut-like project JSON file.

    This creates a draft_content.json that mimics CapCut's project
    structure, which some platforms check for authenticity.

    Args:
        video_path: Path to the rendered video.
        output_dir: Where to save the project stub.
        duration_sec: Video duration in seconds.
        width: Canvas width.
        height: Canvas height.

    Returns:
        Path to the generated project JSON.
    """
    now_ms = int(time.time() * 1000)
    video_name = os.path.basename(video_path)

    project = {
        "id": f"draft_{now_ms}",
        "name": os.path.splitext(video_name)[0],
        "create_time": now_ms // 1000,
        "update_time": now_ms // 1000,
        "version": 360000,
        "platform": {
            "app_id": 0,
            "app_source": "cc",
            "app_version": "3.6.0",
            "device_id": "",
            "hard_codec_support": True,
            "os": "windows",
            "os_version": "10.0"
        },
        "canvas_config": {
            "width": width,
            "height": height,
            "ratio": "original" if width < height else "16:9"
        },
        "duration": int(duration_sec * 1000000),  # microseconds
        "materials": {
            "videos": [
                {
                    "id": f"video_{now_ms}",
                    "path": video_name,
                    "duration": int(duration_sec * 1000000),
                    "width": width,
                    "height": height,
                    "type": "video"
                }
            ],
            "audios": [],
            "texts": [],
            "stickers": [],
            "effects": []
        },
        "tracks": [
            {
                "id": f"track_{now_ms}",
                "type": "video",
                "segments": [
                    {
                        "id": f"seg_{now_ms}",
                        "material_id": f"video_{now_ms}",
                        "target_timerange": {
                            "start": 0,
                            "duration": int(duration_sec * 1000000)
                        },
                        "source_timerange": {
                            "start": 0,
                            "duration": int(duration_sec * 1000000)
                        }
                    }
                ]
            }
        ]
    }

    os.makedirs(output_dir, exist_ok=True)
    stub_path = os.path.join(output_dir, 'draft_content.json')
    with open(stub_path, 'w', encoding='utf-8') as f:
        json.dump(project, f, indent=2, ensure_ascii=False)

    print(f"  📋 CapCut project stub → {stub_path}")
    return stub_path
