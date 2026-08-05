# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
v18 Full Feature Test — Luxury River raw video
Tüm yeni özellikleri aktif olarak test eder.
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from src.services.viral_editor.auto_editor import ViralAutoEditor, EditPreset

RAW_VIDEO = r"ham videolar\1.mp4"
MUSIC     = r"music\cathedral_of_asphalt.mp3"
WATERMARK = r"watermark\watermark.png"
OUTPUT    = r"output\final\1_edited.mp4"

config = EditPreset(
    # Visual
    crop_mode='center',           # 9:16 zaten, center crop yeterli
    enable_zoom=True,
    zoom_max=1.12,
    color_contrast=1.12,
    color_saturation=1.18,

    # Subtitles
    add_subtitles=True,
    use_karaoke=True,
    whisper_model='tiny',
    language='tr',

    # Hook
    enable_hook=False,            # Kısa video, hook gereksiz

    # Emoji + SFX
    add_emojis=True,
    emoji_size=64,
    max_emoji_overlays=6,
    add_sfx=True,
    sfx_volume=0.4,

    # AI Analysis — tüm provider cascade
    use_gemini=True,

    # Narration
    use_narration=True,
    tts_provider='elevenlabs',
    elevenlabs_voice='eric',
    narration_volume=1.0,
    original_audio_volume=0.12,

    # Music
    music_path=MUSIC,
    music_volume=0.10,

    # Watermark
    watermark_path=WATERMARK,

    # Output
    output_width=1080,
    output_height=1920,
    crf=18,
    preset='medium',

    # ═══ v18 YENİ ÖZELLİKLER ═══

    # Stealth & Fingerprint Evasion
    enable_stealth=True,
    enable_fingerprint_evasion=True,
    enable_capcut_signature=True,

    # Color Grading (AI override edebilir, yoksa bu kullanılır)
    color_grade_preset='moody_teal_orange',
    enable_vignette=False,
    enable_film_grain=False,

    # Text Overlays — videoda ekstra yazı istemiyoruz
    enable_text_overlays=False,
    enable_hook_text=False,

    # Monetization
    enable_monetization_check=True,

    # Audio Mix — Golden Ratio
    eq_preset='voice_clarity',
    narration_db=-6.0,
    original_audio_db=-18.0,
    music_db=-14.0,
    sfx_db=-14.0,
)

if __name__ == '__main__':
    editor = ViralAutoEditor()
    result = editor.process(
        input_path=RAW_VIDEO,
        output_path=OUTPUT,
        config=config,
    )
    print(f"\n🎬 v18 TEST TAMAMLANDI: {result}")
