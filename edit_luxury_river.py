# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
Edit: Luxury River Wood & Stone Epoxy Resin Flooring — viral short
Gemini AI → Azure TTS narration → Premium subtitles → Emoji overlays → Visual effects → FFmpeg
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from viral_editor.auto_editor import ViralAutoEditor, EditPreset

input_path  = "output/3_raw_videos/Luxury River Wood & Stone Epoxy Resin Flooring.mp4"
output_path = "output/final/luxury_river_viral.mp4"

if not os.path.isfile(input_path):
    print(f"❌ Video not found: {input_path}")
    sys.exit(1)

os.makedirs(os.path.dirname(output_path), exist_ok=True)

config = EditPreset(
    # Visual  — source is already 720×1280 (9:16)
    crop_mode='center',
    enable_zoom=True,
    zoom_max=1.12,
    color_contrast=1.08,
    color_saturation=1.12,

    # Audio
    remove_silences=False,
    min_silence_duration=0.5,
    normalize_lufs=-14.0,

    # Background music — Cathedral of Asphalt (first 10s trimmed)
    music_path='music/cathedral_of_asphalt.mp3',
    music_volume=0.22,

    # Subtitles
    add_subtitles=True,
    subtitle_style='viral',
    use_karaoke=True,
    whisper_model='base',
    language=None,

    # Hook — keep full duration
    enable_hook=False,

    # Emoji overlays — AI-directed positioning
    add_emojis=True,
    emoji_size=150,
    max_emoji_overlays=8,

    # SFX
    add_sfx=True,
    sfx_volume=0.25,

    # Duration — keep full video
    max_duration=None,

    # AI Director — Multi-Provider Cascade
    use_gemini=True,
    provider_keys={},

    # Narration — ElevenLabs TTS voiceover (Eric — Smooth, Trustworthy)
    use_narration=True,
    tts_provider='elevenlabs',
    elevenlabs_voice='eric',
    narration_volume=1.8,
    original_audio_volume=0.05,

    # Output quality
    output_width=1080,
    output_height=1920,
    crf=18,
    preset='medium',
)

editor = ViralAutoEditor()
result = editor.process(
    input_path=input_path,
    output_path=output_path,
    preset='viral',
    config=config,
)
print(f"\n🎉 Final video: {result}")
