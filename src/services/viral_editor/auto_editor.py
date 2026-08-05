# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
ViralAutoEditor — Master Controller

Orchestrates all modules to transform raw 16:9 footage
into viral 9:16 content in a single automated pipeline.

Usage:
    from src.services.viral_editor.auto_editor import ViralAutoEditor
    
    editor = ViralAutoEditor()
    result = editor.process('raw_footage.mp4', preset='viral')
"""

import os
import time
from dataclasses import dataclass, field
from typing import Optional, List
from .visual_engineer import VisualEngineer
from .audio_engineer import AudioEngineer
from .subtitle_engine import SubtitleEngine
from .hook_finder import HookFinder
from .ffmpeg_pipeline import FFmpegPipeline
from .emoji_overlay import EmojiOverlayEngine
from .sfx_generator import SfxGenerator
from .gemini_analyzer import GeminiAnalyzer, GeminiManifest
from .multi_provider_analyzer import (
    MultiProviderAnalyzer,
    add_provider_key,
    load_provider_keys_from_env,
    load_provider_keys_from_json,
)
from .azure_tts import AzureTTS, NarrationResult
from .elevenlabs_tts import ElevenLabsTTS
from .color_grade import build_color_grade_filter
from .text_overlay import build_hook_text_filter, build_moment_text_filters
from .fingerprint_evasion import (
    generate_evasion_params, append_dummy_atom, print_evasion_summary,
)
from .capcut_signature import apply_capcut_signature, generate_capcut_project_stub
from .monetization_check import validate_for_monetization, generate_youtube_meta
from .script_reviewer import ScriptReviewer
from .phantom_mask import init_phantom


@dataclass
class EditPreset:
    """Full editing configuration"""

    # Visual
    crop_mode: str = 'saliency'          # 'saliency' | 'center'
    enable_zoom: bool = True
    zoom_max: float = 1.15
    enable_privacy_blur: bool = False
    color_contrast: float = 1.10
    color_saturation: float = 1.15

    # Audio
    remove_silences: bool = True
    min_silence_duration: float = 0.5
    music_path: Optional[str] = None
    music_volume: float = 0.15
    normalize_lufs: float = -14.0

    # Subtitles
    add_subtitles: bool = True
    subtitle_style: str = 'viral'        # 'viral' | 'cinematic' | 'minimal'
    use_karaoke: bool = True
    whisper_model: str = 'base'
    language: Optional[str] = None       # None = auto-detect

    # Hook
    enable_hook: bool = True
    hook_duration: float = 4.0

    # Emoji overlays
    add_emojis: bool = True
    emoji_size: int = 100
    max_emoji_overlays: int = 15

    # SFX
    add_sfx: bool = True
    sfx_volume: float = 0.5

    # Trimming
    max_duration: Optional[float] = None  # None = full video, e.g. 60.0 for 1 min

    # AI Analysis (Multi-Provider Cascade)
    use_gemini: bool = False              # Enable AI-directed editing
    gemini_api_key: Optional[str] = None  # Override default key
    provider_keys: Optional[dict] = None  # {"sambanova": ["key"], "siliconflow": ["key"], ...}

    # Narration — AI-written voiceover
    use_narration: bool = False           # Gemini writes script → TTS voices it
    tts_provider: str = 'elevenlabs'      # 'elevenlabs' (default) or 'azure'
    elevenlabs_voice: str = 'eric'        # eric, brian, george, daniel, liam, charlie
    azure_tts_key: Optional[str] = None   # Override default Azure key
    azure_tts_voice: str = 'male'         # 'male' (Ahmet) or 'female' (Emel)
    narration_volume: float = 1.0         # Narration audio volume
    original_audio_volume: float = 0.15   # Lower original audio when narration is on

    # Output
    output_width: int = 1080
    output_height: int = 1920
    crf: int = 18
    preset: str = 'medium'               # FFmpeg preset
    output_suffix: str = '_viral'

    # Watermark
    watermark_path: Optional[str] = None  # Path to PNG watermark (RGBA)

    # ── v18: Stealth & Fingerprint Evasion ──
    enable_stealth: bool = True           # Master switch for all evasion
    enable_fingerprint_evasion: bool = True
    enable_capcut_signature: bool = True

    # ── v18: Color Grading ──
    color_grade_preset: Optional[str] = None  # AI-selected or manual override
    enable_vignette: bool = False
    enable_film_grain: bool = False

    # ── v18: Text Overlays ──
    enable_text_overlays: bool = True
    enable_hook_text: bool = True

    # ── v18: Monetization ──
    enable_monetization_check: bool = True

    # ── v18: Audio Mix ──
    eq_preset: Optional[str] = None       # voice_clarity | warm_broadcast | crisp_podcast
    narration_db: float = -6.0            # Golden ratio defaults
    original_audio_db: float = -18.0
    music_db: float = -14.0
    sfx_db: float = -14.0


# Pre-built presets
PRESETS = {
    'viral': EditPreset(
        crop_mode='saliency',
        enable_zoom=True,
        remove_silences=True,
        add_subtitles=True,
        use_karaoke=True,
        enable_hook=True,
        add_emojis=True,
        add_sfx=True,
        color_contrast=1.12,
        color_saturation=1.18,
        # v18 stealth defaults
        enable_stealth=True,
        enable_fingerprint_evasion=True,
        enable_capcut_signature=True,
        enable_text_overlays=True,
        enable_hook_text=True,
        enable_monetization_check=True,
        eq_preset='voice_clarity',
    ),
    'cinematic': EditPreset(
        crop_mode='saliency',
        enable_zoom=False,
        remove_silences=False,
        add_subtitles=True,
        subtitle_style='cinematic',
        use_karaoke=False,
        enable_hook=False,
        color_contrast=1.15,
        color_saturation=1.05,
        crf=16,
    ),
    'fast': EditPreset(
        crop_mode='center',
        enable_zoom=False,
        remove_silences=True,
        add_subtitles=True,
        use_karaoke=False,
        enable_hook=False,
        whisper_model='tiny',
        preset='fast',
        crf=23,
    ),
    'podcast': EditPreset(
        crop_mode='center',
        enable_zoom=False,
        remove_silences=True,
        min_silence_duration=0.8,
        add_subtitles=True,
        use_karaoke=True,
        enable_hook=False,
        color_contrast=1.05,
        color_saturation=1.08,
    ),
}


# ── Local QC — instant, no API, always runs ──────────────────────────────────
def _local_qc_narration(lines, video_duration: float = 0.0):
    """
    Rule-based narration cleanup. Runs instantly without any API call.
    Fixes: 2nd-person address, emoji in text, punctuation, CTA leakage.
    """
    import re

    _EMOJI_RE = re.compile(
        "["  # noqa
        "\U0001F300-\U0001F9FF"
        "\U00002600-\U000027BF"
        "\U0001FA00-\U0001FA9F"
        "]+",
        flags=re.UNICODE,
    )

    # 2nd-person patterns → replacement string (empty = delete phrase)
    _SECOND_PERSON = [
        (r'\bbak[ı]n[!,]?\s*', ''),
        (r'\bdikkat edin[!,]?\s*', ''),
        (r'\bgördünüz mü\??\s*', 'işte bu anda '),
        (r'\bgörüyorsunuz\s*', ''),
        (r'\bhayret edin\s*', ''),
        (r'\bbildiniz mi\??\s*', ''),
        (r'\bsizi[a-z]*\b', 'insanları'),
        (r'\bsize\b', 'buraya'),
        (r'\bsizin\b', 'onun'),
        (r'(?<![a-zA-ZğĞüÜşŞıİöÖçÇ])siz(?![a-zA-ZğĞüÜşŞıİöÖçÇ])', 'herkes'),
    ]

    _CTA_WORDS = ('abone', 'beğen', 'takip et', 'yorum yap', 'paylaş')

    # Material terminology fixes (channel: renovation/construction/restoration)
    _MATERIAL_FIXES = [
        # (wrong_pattern, correct_replacement)
        (r'\bsuyu dök', 'epoksi reçineyi dök'),
        (r'\bsuyu\b', 'reçineyi'),
        (r'\bsu dök', 'epoksi dök'),
        (r'\bçamuru', 'harcı'),
        (r'\bçamur\b', 'harç'),
        (r'\bboyayı sür', 'macunu sür'),
    ]

    cleaned = []
    for i, nl in enumerate(lines):
        txt = (nl.text or '').strip()

        # Remove emoji from spoken text
        txt = _EMOJI_RE.sub('', txt).strip()

        # 2nd-person fixes
        for pat, repl in _SECOND_PERSON:
            txt = re.sub(pat, repl, txt, flags=re.IGNORECASE)

        # Material terminology fixes (epoksi ≠ su, etc)
        for mat_pat, mat_repl in _MATERIAL_FIXES:
            txt = re.sub(mat_pat, mat_repl, txt, flags=re.IGNORECASE)

        # ═══════════════════════════════════════════════════════════
        # TTS NOKTALAMA TEMİZLİĞİ (ElevenLabs doğal konuşma)
        # Gereksiz noktalama = robotik/saçma telaffuz
        # ═══════════════════════════════════════════════════════════
        
        # 1. Çoklu virgül temizle (max 2 virgül per cümle)
        while txt.count(',') > 2:
            # En kısa virgüllü segmenti bul ve virgülü sil
            parts = txt.split(',')
            min_idx = min(range(len(parts)-1), key=lambda i: len(parts[i]))
            parts[min_idx] = parts[min_idx] + parts[min_idx+1]
            del parts[min_idx+1]
            txt = ','.join(parts)
        
        # 2. Art arda virgül temizle
        txt = re.sub(r',\s*,', ',', txt)
        
        # 3. Gereksiz virgül kalıpları temizle
        txt = re.sub(r',\s+ve\b', ' ve', txt)  # ", ve" → " ve"
        txt = re.sub(r',\s+ama\b', ' ama', txt)  # ", ama" → " ama"
        txt = re.sub(r',\s+çünkü\b', ' çünkü', txt)
        txt = re.sub(r'^\s*,\s*', '', txt)  # Başta virgül
        txt = re.sub(r',\s*$', '', txt)  # Sonda virgül (nokta öncesi)
        
        # 4. Çoklu nokta temizle (... hariç)
        txt = re.sub(r'\.{4,}', '...', txt)  # 4+ nokta → 3 nokta
        txt = re.sub(r'(?<!\.)\.\.(?!\.)', '.', txt)  # Tam 2 nokta → 1 nokta
        
        # 5. Cümle ortasında yanlış nokta temizle
        # Örn: "Adam. çalışıyor" → "Adam çalışıyor"
        txt = re.sub(r'\.\s+([a-zçğıöşü])', r' \1', txt)
        
        # 6. Çoklu ünlem/soru temizle
        txt = re.sub(r'!{2,}', '!', txt)
        txt = re.sub(r'\?{2,}', '?', txt)
        txt = re.sub(r'!\?|\?!', '?', txt)

        # Collapse multiple spaces
        txt = re.sub(r'\s{2,}', ' ', txt).strip()

        # Determine position
        is_last = (i == len(lines) - 1)

        # Enforce punctuation — akıllı kural:
        # Eğer bir sonraki satır BÜYÜK harfle başlıyorsa → yeni cümle başlıyor
        #   → mevcut satır cümle sonu = nokta kalsın
        # Eğer bir sonraki satır KÜÇÜK harfle başlıyorsa → aynı cümle devam ediyor
        #   → mevcut satır virgül almalı (TTS doğal akış)
        _TR_UPPER = set('ABCÇDEFGĞHIİJKLMNOÖPQRSŞTUÜVWXYZ')
        _TR_LOWER = set('abcçdefgğhıijklmnoöpqrsştuüvwxyz')
        if txt:
            if is_last:
                # Son satır: terminal noktalama olmalı
                if txt[-1] not in '.!?…':
                    txt += '.'
            else:
                # Sonraki satırın ilk harfine bak
                next_txt = ''
                for j in range(i + 1, len(lines)):
                    next_txt = (lines[j].text or '').strip()
                    if next_txt:
                        break
                next_starts_upper = bool(next_txt) and next_txt[0] in _TR_UPPER
                next_starts_lower = bool(next_txt) and next_txt[0] in _TR_LOWER

                if next_starts_upper:
                    # Sonraki satır yeni cümle → mevcut satır cümle sonu = nokta
                    if txt[-1] in ',':
                        txt = txt[:-1] + '.'
                    elif txt[-1] not in '.!?…':
                        txt += '.'
                elif next_starts_lower:
                    # Sonraki satır devam → virgül zorunlu
                    if txt[-1] in '.':
                        txt = txt[:-1] + ','
                    elif txt[-1] not in ',!?…':
                        txt += ','
                else:
                    # Belirsiz → mevcut noktalama kalsın, yoksa nokta ekle
                    if txt[-1] not in '.!?,…':
                        txt += '.'
        if not is_last:
            for cta in _CTA_WORDS:
                if cta in txt.lower():
                    txt = ''
                    break

        if txt:
            # Split lines >3 words into two halves — prevents subtitle overflow
            # 3 kelime = ~15 karakter, ekrana kesin sığar
            _words = txt.split()
            if len(_words) > 3 and nl.start < nl.end:
                from src.services.viral_editor.gemini_analyzer import NarrationLine as _NL
                _mid = len(_words) // 2
                _text_a = ' '.join(_words[:_mid])
                _text_b = ' '.join(_words[_mid:])
                # First half = comma (continuation), second half keeps original punctuation
                if _text_a and _text_a[-1] in '.!?…':
                    _text_a = _text_a[:-1]  # strip ending period
                _text_a += ','  # always comma for first half
                if _text_b and _text_b[-1] not in '.!?,…':
                    _text_b += '.'
                _mid_t = nl.start + (nl.end - nl.start) * (_mid / len(_words))
                _emo = getattr(nl, 'emotion', 'neutral')
                cleaned.append(_NL(text=_text_a, start=nl.start, end=_mid_t, emotion=_emo))
                cleaned.append(_NL(text=_text_b, start=_mid_t, end=nl.end, emotion=_emo))
            else:
                nl.text = txt
                cleaned.append(nl)

    # ═══════════════════════════════════════════════════════════════
    # FRAGMENT BİRLEŞTİRME: küçük harfle başlayan satır = öncekinin devamı
    # Örn: "Şeffaf epoksi reçine." + "yavaşça dökülüyor."
    #       → "yavaşça" küçük harfle başlar → birleştir
    #       → "Şeffaf epoksi reçine yavaşça dökülüyor."
    # ═══════════════════════════════════════════════════════════════
    from src.services.viral_editor.gemini_analyzer import NarrationLine as _NL2
    merged = []
    for item in cleaned:
        txt_item = item.text or ''
        # If this line starts with a lowercase Turkish letter, it's a continuation fragment
        lowercase_tr = set('abcçdefgğhıijklmnoöpqrsştuüvwxyz')
        if merged and txt_item and txt_item[0] in lowercase_tr:
            prev = merged[-1]
            # Strip prev's trailing punctuation before joining
            prev_txt = (prev.text or '').rstrip('.,')
            combined = prev_txt + ' ' + txt_item.lstrip()
            merged[-1] = _NL2(
                text=combined,
                start=prev.start,
                end=item.end,
                emotion=prev.emotion,
            )
        else:
            merged.append(item)

    # Final pass: noktalama akıllı düzeltme
    # Sonraki satır küçük harfle başlıyorsa → virgül (devam cümlesi)
    # Sonraki satır büyük harfle başlıyorsa → nokta (yeni cümle başı)
    _UP2 = set('ABCÇDEFGĞHIİJKLMNOÖPQRSŞTUÜVWXYZ')
    _LO2 = set('abcçdefgğhıijklmnoöpqrsştuüvwxyz')
    for idx2 in range(len(merged) - 1):
        t = (merged[idx2].text or '').rstrip()
        if not t:
            continue
        nxt = (merged[idx2 + 1].text or '').lstrip()
        if nxt and nxt[0] in _LO2:
            # Devam → virgül
            if t[-1] in '.':
                merged[idx2].text = t[:-1] + ','
            elif t[-1] not in ',!?…':
                merged[idx2].text = t + ','
        elif nxt and nxt[0] in _UP2:
            # Yeni cümle → nokta
            if t[-1] in ',':
                merged[idx2].text = t[:-1] + '.'
            elif t[-1] not in '.!?…':
                merged[idx2].text = t + '.'

    return merged if merged else lines


class ViralAutoEditor:
    """
    Master orchestrator for autonomous viral video editing.

    Pipeline:
      1. ANALYZE  → Audio VAD + Energy + Saliency + Faces
      2. SCRIPT   → Transcribe + Sentiment + Hook selection
      3. COMPOSE  → Build segment map + subtitle file
      4. RENDER   → Single-pass FFmpeg execution
    """

    def __init__(self):
        self.visual: Optional[VisualEngineer] = None
        self.audio: Optional[AudioEngineer] = None
        self.subtitles: Optional[SubtitleEngine] = None
        self.hook_finder: Optional[HookFinder] = None
        self.emoji_engine: Optional[EmojiOverlayEngine] = None
        self.sfx_gen: Optional[SfxGenerator] = None
        self.gemini: Optional[GeminiAnalyzer] = None
        self.gemini_manifest: Optional[GeminiManifest] = None
        self.tts: Optional[AzureTTS] = None
        self.narration_result: Optional[NarrationResult] = None

    def process(self, input_path: str,
                output_path: Optional[str] = None,
                preset: str = 'viral',
                config: Optional[EditPreset] = None,
                music_path: Optional[str] = None) -> str:
        """
        Full autonomous edit pipeline.

        Args:
            input_path: Path to raw 16:9 video
            output_path: Output path (auto-generated if None)
            preset: 'viral' | 'cinematic' | 'fast' | 'podcast'
            config: Custom EditPreset (overrides preset)
            music_path: Background music file path

        Returns:
            Path to the rendered 9:16 video
        """
        t0 = time.time()

        # Load config
        if config is None:
            config = PRESETS.get(preset, PRESETS['viral'])

        if music_path:
            config.music_path = music_path

        # Auto output path
        if output_path is None:
            base = os.path.splitext(input_path)[0]
            output_path = f"{base}{config.output_suffix}.mp4"

        self._print_banner(input_path, output_path, preset)

        # ═══════════════════════════════════════════════════════════
        # PHASE 0: TRIM (if max_duration set)
        # ═══════════════════════════════════════════════════════════
        work_input = input_path
        if config.max_duration:
            work_input = self._smart_trim(input_path, config.max_duration, output_path)

        # ═══════════════════════════════════════════════════════════
        # PHASE 0.5: AI ANALYSIS (Multi-Provider Cascade)
        # ═══════════════════════════════════════════════════════════
        if config.use_gemini:
            print("\n🤖 PHASE 0.5: AI DIRECTOR (Multi-Provider)")
            print("─" * 50)

            # Initialize Phantom Mask — proxy rotation + fingerprint randomization
            try:
                init_phantom(force_refresh=True)
            except Exception as _pe:
                print(f"  ⚠️ Phantom init notice: {_pe} (continuing without proxy)")

            # Load provider API keys ONLY if health check hasn't been done yet
            # (aegis_launcher does health check → removes broken keys → we must NOT reload them!)
            if not MultiProviderAnalyzer._health_checked:
                load_provider_keys_from_env()
                load_provider_keys_from_json("api/secrets.json")
            if config.provider_keys:
                for pname, pkeys in config.provider_keys.items():
                    if isinstance(pkeys, str):
                        pkeys = [pkeys]
                    for pk in pkeys:
                        add_provider_key(pname, pk)

            # ── FAST AI: Retry up to 5x, 429 quota = 60s visible wait ──
            for _ai_attempt in range(1, 6):
                try:
                    if _ai_attempt > 1:
                        print(f"\n  🔄 AI Retry #{_ai_attempt}...", flush=True)
                    multi_analyzer = MultiProviderAnalyzer(
                        gemini_api_keys=([config.gemini_api_key] if config.gemini_api_key else None),
                    )
                    self.gemini_manifest = multi_analyzer.analyze_video(work_input)
                    self._ai_provider = multi_analyzer._successful_provider
                    self._ai_model = multi_analyzer._successful_model
                    break  # success
                except Exception as e:
                    err_str = str(e)
                    print(f"  ⚠️  AI attempt #{_ai_attempt} failed: {e}")
                    if _ai_attempt >= 5:
                        # CRITICAL: AI fail = video skip. Original audio subtitle YASAK!
                        raise RuntimeError(
                            f"AI analiz başarısız (5 deneme). Video skip edildi. "
                            f"Neden: {e}"
                        )
                    # 429 quota: wait 60s visibly before retry
                    if "429" in err_str or "quota" in err_str.lower():
                        print(f"  🕐 Gemini quota doldu — 60s bekleniyor (sonra retry #{_ai_attempt+1})...", flush=True)
                        import time as _t
                        for _sec in range(60, 0, -5):
                            print(f"    ⏱  {_sec}s...", flush=True)
                            _t.sleep(5)

        # ═══════════════════════════════════════════════════════════
        # PHASE 0.5b: YOUTUBE SEO — Save title to master titles list
        # ═══════════════════════════════════════════════════════════
        if self.gemini_manifest and self.gemini_manifest.youtube_title:
            try:
                video_basename = os.path.splitext(os.path.basename(input_path))[0]
                out_dir = os.path.dirname(os.path.abspath(output_path))
                os.makedirs(out_dir, exist_ok=True)

                yt_title = self.gemini_manifest.youtube_title
                yt_tags = self.gemini_manifest.youtube_tags or []

                # Append title to master titles list file
                titles_path = os.path.join(out_dir, "video_titles.txt")
                with open(titles_path, 'a', encoding='utf-8') as f:
                    f.write(f"{video_basename}: {yt_title}\n")

                print(f"\n📺 YOUTUBE SEO")
                print("─" * 50)
                print(f"  📌 Başlık: {yt_title}")
                print(f"  🏷️  Tags: {len(yt_tags)} adet")
                print(f"  💾 Başlık kaydedildi → video_titles.txt")
            except Exception as e:
                print(f"  ⚠️  YouTube SEO save failed: {e}")

        # ═══════════════════════════════════════════════════════════
        # PHASE 0.6: v18 — MONETIZATION CHECK + EVASION PARAMS
        # ═══════════════════════════════════════════════════════════
        evasion_params = None
        monetization_report = None

        if config.enable_monetization_check and self.gemini_manifest:
            print("\n💰 PHASE 0.6a: MONETIZATION CHECK")
            print("─" * 50)
            try:
                monetization_report = validate_for_monetization(self.gemini_manifest)
                score_emoji = "✅" if monetization_report.score >= 80 else ("⚠️" if monetization_report.score >= 50 else "🚫")
                print(f"  {score_emoji} Monetization Score: {monetization_report.score}/100")
                if monetization_report.warnings:
                    for w in monetization_report.warnings:
                        print(f"   ⚠ {w}")
                if monetization_report.blockers:
                    for b in monetization_report.blockers:
                        print(f"   🚫 {b}")
            except Exception as e:
                print(f"  ⚠️  Monetization check failed: {e}")

        if config.enable_stealth and config.enable_fingerprint_evasion:
            print("\n🛡️ PHASE 0.6b: FINGERPRINT EVASION")
            print("─" * 50)
            evasion_params = generate_evasion_params(work_input)
            print_evasion_summary(evasion_params)

        # Use AI-recommended color grade if available
        if self.gemini_manifest and self.gemini_manifest.color_grade_target:
            ai_cg = self.gemini_manifest.color_grade_target
            if ai_cg != 'none' and config.color_grade_preset is None:
                config.color_grade_preset = ai_cg
                print(f"  🎨 AI color grade: {ai_cg}")

        # Use AI-recommended EQ preset if available
        if self.gemini_manifest and self.gemini_manifest.audio_mix_recommendation:
            amr = self.gemini_manifest.audio_mix_recommendation
            if amr.eq_preset and config.eq_preset is None:
                config.eq_preset = amr.eq_preset
            if amr.narration_db:
                config.narration_db = amr.narration_db
            if amr.music_db:
                config.music_db = amr.music_db
            if amr.sfx_db:
                config.sfx_db = amr.sfx_db

        # ═══════════════════════════════════════════════════════════
        # PHASE 0.7a: NARRATION SCRIPT QC (Double-Check before TTS)
        # ═══════════════════════════════════════════════════════════
        narration_path = None
        video_duration = 0.0
        if (config.use_narration and self.gemini_manifest
                and self.gemini_manifest.narration_lines):
            # Get video duration (needed for both QC and TTS)
            import subprocess as _sp, json as _js
            _probe = _sp.run([
                'ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
                '-of', 'json', work_input
            ], capture_output=True, text=True)
            video_duration = float(_js.loads(_probe.stdout)['format']['duration'])

            # ── PRE-GUARD: Trim excess narration for short videos (<25s) ───
            # Prevents TTS audio from exceeding video length
            _max_words = int((video_duration - 1.0) * 2.5)  # 2.5 words/sec budget
            if video_duration < 25:
                _total_words = sum(len(nl.text.split()) for nl in self.gemini_manifest.narration_lines)
                if _total_words > _max_words:
                    print(f"  ✂️  Kısa video koruması: {_total_words} kelime > {_max_words} limit")
                    _kept = []
                    _running = 0
                    for nl in self.gemini_manifest.narration_lines:
                        _wc = len(nl.text.split())
                        if _running + _wc <= _max_words:
                            _kept.append(nl)
                            _running += _wc
                        else:
                            # Keep partial if room
                            _remaining = _max_words - _running
                            if _remaining >= 3:
                                _words = nl.text.split()
                                nl.text = ' '.join(_words[:_remaining])
                                if nl.text[-1] not in '.!?':
                                    nl.text += '.'
                                _kept.append(nl)
                            break
                    self.gemini_manifest.narration_lines = _kept
                    print(f"  → {len(_kept)} satır, {sum(len(nl.text.split()) for nl in _kept)} kelime kaldı")

            # ── STEP 1: Instant local QC (always runs, no API) ──────────
            self.gemini_manifest.narration_lines = _local_qc_narration(
                self.gemini_manifest.narration_lines, video_duration
            )
            _local_count = len(self.gemini_manifest.narration_lines)
            print(f"  ✅ Local QC: {_local_count} lines cleaned")

            # ── STEP 2: AI QC — 1st pass (score tracked) ────────────────
            _qc_score = 10  # assume perfect until proven otherwise
            try:
                reviewer = ScriptReviewer()
                _ai_reviewed, _qc_score = reviewer.review_narration_scored(
                    narration_lines=self.gemini_manifest.narration_lines,
                    video_duration=video_duration,
                )
                self.gemini_manifest.narration_lines = _local_qc_narration(
                    _ai_reviewed, video_duration
                )
                print(f"  📊 QC Pass 1 skor: {_qc_score}/10")
            except Exception as e:
                print(f"  ℹ️  AI QC-1 skipped ({e})")

            # ── STEP 3: AI QC — 2nd pass if score < 8 (revision loop) ──
            if _qc_score < 8:
                try:
                    print(f"  🔄 Skor düşük ({_qc_score}/10), 2. revize başlatılıyor...")
                    reviewer2 = ScriptReviewer()
                    _ai_reviewed2, _qc_score2 = reviewer2.review_narration_scored(
                        narration_lines=self.gemini_manifest.narration_lines,
                        video_duration=video_duration,
                    )
                    self.gemini_manifest.narration_lines = _local_qc_narration(
                        _ai_reviewed2, video_duration
                    )
                    print(f"  📊 QC Pass 2 skor: {_qc_score2}/10")
                except Exception as e:
                    print(f"  ℹ️  AI QC-2 skipped ({e})")

            self.gemini_manifest.narration_full_text = ' '.join(
                nl.text for nl in self.gemini_manifest.narration_lines
            )

        # ═══════════════════════════════════════════════════════════        # PHASE 0.7a-POST: OUTRO + NARRATION TIME-STRETCH
        # Ensures narration covers full video. Adds mandatory subscribe
        # outro line at the end of every video.
        # ═════════════════════════════════════════════════════════
        if (config.use_narration and self.gemini_manifest
                and self.gemini_manifest.narration_lines
                and video_duration > 0):
            from .gemini_analyzer import NarrationLine as _NL
            _lines = self.gemini_manifest.narration_lines

            # 1) Standardize outro: REMOVE all AI-generated CTA lines, then
            #    append ONE fixed outro for videos >= 30s only.
            #    This ensures the outro never varies between videos.
            _OUTRO = "Beğenip abone olmayı unutmayın, bir sonraki videoda görüşürüz."
            _CTA_KEYWORDS = ['abone', 'beğen', 'takip', 'subscribe']
            _removed_cta = [nl for nl in _lines
                            if any(kw in nl.text.lower() for kw in _CTA_KEYWORDS)]
            if _removed_cta:
                _lines = [nl for nl in _lines
                          if not any(kw in nl.text.lower() for kw in _CTA_KEYWORDS)]
                self.gemini_manifest.narration_lines = _lines
                print(f"  🗑️  Removed {len(_removed_cta)} AI-generated CTA line(s)")
            if video_duration >= 30 and _lines:
                _last = _lines[-1]
                _outro_start = round(_last.end + 0.4, 2)
                _outro_dur = round(len(_OUTRO.split()) / 2.2, 2)  # 2.2 words/sec
                _outro_end = round(min(_outro_start + _outro_dur, video_duration - 0.5), 2)
                if _outro_end > _outro_start + 1.0:
                    _lines.append(_NL(
                        start=_outro_start, end=_outro_end,
                        text=_OUTRO, emotion="warm"
                    ))
                    print(f"  ➕ Outro (standart, 30s+): [{_outro_start}s–{_outro_end}s]")
            elif video_duration < 30:
                print(f"  ⏭️  Outro atlandı: video {video_duration:.1f}s < 30s")

            # 2) Time-stretch: ensure narration covers at least 85% of video
            _target = max(1.0, video_duration - 2.0)  # leave 2s gap at end
            _last_end = max(nl.end for nl in _lines)
            if _last_end < _target * 0.85:
                _scale = _target / _last_end
                print(f"  📏 Narration stretch: {_last_end:.1f}s → {_target:.1f}s (×{_scale:.2f})")
                for nl in _lines:
                    nl.start = round(nl.start * _scale, 2)
                    nl.end = round(min(nl.end * _scale, video_duration - 0.3), 2)
            elif _last_end > (video_duration - 0.3):
                # Clip if over video duration
                for nl in _lines:
                    nl.end = min(nl.end, video_duration - 0.3)

            self.gemini_manifest.narration_full_text = ' '.join(
                nl.text for nl in _lines
            )

        # ═════════════════════════════════════════════════════════        # PHASE 0.7b: NARRATION TTS (Synthesize revised script)
        # ═══════════════════════════════════════════════════════════
        if (config.use_narration and self.gemini_manifest
                and self.gemini_manifest.narration_lines):
            provider_label = "ElevenLabs" if config.tts_provider == 'elevenlabs' else "Azure TTS"
            print(f"\n🎙️ PHASE 0.7b: NARRATION VOICEOVER ({provider_label})")
            print("─" * 50)
            out_dir = os.path.dirname(os.path.abspath(output_path))
            tts_dir = os.path.join(out_dir, 'temp_tts')

            try:
                if config.tts_provider == 'elevenlabs':
                    self.tts = ElevenLabsTTS(
                        voice=config.elevenlabs_voice,
                    )
                    # ElevenLabsTTS now handles key rotation + Azure fallback internally
                else:
                    tts_key = config.azure_tts_key or os.environ.get("AZURE_SPEECH_KEY", "")
                    self.tts = AzureTTS(
                        api_key=tts_key,
                        voice=config.azure_tts_voice,
                    )
                # ─── SMART DURATION: Video'dan 2s kısa üret (anlam bütünlüğü korunsun) ───
                # TTS'e kısa süre verirsek AI cümleleri/tempoyu buna göre ayarlar
                # Sonradan kırpmak cümleyi ortadan keser = anlam bozulur!
                safe_target = max(video_duration - 2.0, 5.0)  # minimum 5s
                
                self.narration_result = self.tts.synthesize_narration(
                    narration_lines=self.gemini_manifest.narration_lines,
                    output_dir=tts_dir,
                    target_duration=safe_target,
                )
                narration_path = self.narration_result.audio_path
                print(f"  ✅ Narration audio: {narration_path}")
                print(f"  ⏱️  Duration: {self.narration_result.duration:.1f}s (hedef: {safe_target:.1f}s, video: {video_duration:.1f}s)")
                print(f"  📝 Words tracked: {len(self.narration_result.words)}")

                # ─── EMERGENCY TRIM (sadece edge case için) ────────────────────
                # Eğer TTS hala videodan 1.5s'den az kısaysa → acil kırp
                # (Normalde safe_target=video-2s verdiğimiz için olmamalı)
                if self.narration_result.duration > video_duration - 1.5:
                    print(f"  ⚠️  Narrasyon ({self.narration_result.duration:.1f}s) video-1.5s'den ({video_duration-1.5:.1f}s) uzun!")
                    print(f"  ✂️  Acil kırpma (anlam kaybı olabilir)...")
                    import subprocess as _sp2
                    _trimmed_narr = narration_path.replace('.wav', '_trimmed.wav')
                    if not _trimmed_narr.endswith('_trimmed.wav'):
                        _trimmed_narr = narration_path + '_trimmed.wav'
                    _target_dur = round(video_duration - 2.0, 2)  # 2s margin
                    _sp2.run([
                        'ffmpeg', '-y', '-i', narration_path,
                        '-t', str(_target_dur),
                        '-acodec', 'pcm_s16le', '-ar', '44100', '-ac', '1',
                        _trimmed_narr,
                        '-loglevel', 'quiet'
                    ], check=True)
                    if os.path.exists(_trimmed_narr):
                        narration_path = _trimmed_narr
                        self.narration_result.audio_path = _trimmed_narr
                        self.narration_result.duration = _target_dur
                        print(f"  ✅ Kırpıldı: {self.narration_result.duration:.1f}s (video: {video_duration:.1f}s)")
            except Exception as e:
                # HARD FAIL — narration is mandatory; do NOT silently fallback
                raise RuntimeError(
                    f"Narration TTS başarısız — video işleme durduruldu.\n"
                    f"Neden: {e}\n"
                    f"ElevenLabs API key'ini veya bağlantını kontrol et!"
                ) from e

        # ═══════════════════════════════════════════════════════════
        # PHASE 1: ANALYZE
        # ═══════════════════════════════════════════════════════════
        print("\n📊 PHASE 1/5: ANALYSIS")
        print("─" * 50)

        self.audio = AudioEngineer(work_input)
        self.audio.extract_audio()
        audio_profile = self.audio.analyze(
            min_silence_dur=config.min_silence_duration
        )

        self.visual = VisualEngineer(work_input)
        if config.crop_mode == 'saliency':
            self.visual.analyze_saliency(sample_interval=0.5)
        else:
            cx = (self.visual.src_w - self.visual.crop_w) // 2
            from .visual_engineer import CropWindow
            self.visual.crop_keyframes = [
                CropWindow(0.0, cx, 0, self.visual.crop_w, self.visual.crop_h)
            ]

        # Override crop keyframes with Gemini focus points
        if self.gemini_manifest and self.gemini_manifest.segments:
            from .visual_engineer import CropWindow
            gemini_crops = []
            for seg in self.gemini_manifest.segments:
                # Convert normalized (0-1) to pixel coords
                cx = int(seg.crop_x * self.visual.src_w) - self.visual.crop_w // 2
                cx = max(0, min(cx, self.visual.src_w - self.visual.crop_w))
                cy = int(seg.crop_y * self.visual.src_h) - self.visual.crop_h // 2
                cy = max(0, min(cy, self.visual.src_h - self.visual.crop_h))
                gemini_crops.append(
                    CropWindow(seg.start, cx, cy, self.visual.crop_w, self.visual.crop_h)
                )
            if gemini_crops:
                self.visual.crop_keyframes = gemini_crops
                print(f"  🤖 Gemini overrode crop: {len(gemini_crops)} focus keyframes")

        if config.enable_zoom:
            self.visual.compute_zoom_keyframes(
                audio_profile.energy_peaks, zoom_max=config.zoom_max
            )
        if config.enable_privacy_blur:
            self.visual.detect_privacy_regions(sample_interval=1.0)

        # ═══════════════════════════════════════════════════════════
        # PHASE 2: SCRIPT
        # ═══════════════════════════════════════════════════════════
        print("\n📝 PHASE 2/5: SCRIPTING")
        print("─" * 50)

        ass_path = None
        words = []

        if config.add_subtitles:
            self.subtitles = SubtitleEngine(
                model_size=config.whisper_model,
                font_size=80,
            )

            # If narration is available, use narration-based subtitles
            if self.narration_result and self.narration_result.words:
                print("  🎙️ Using NARRATION subtitles (from Azure TTS)")
                ass_path = os.path.splitext(output_path)[0] + '.ass'
                self.subtitles.generate_narration_ass(
                    narration_result=self.narration_result,
                    output_path=ass_path,
                    video_width=config.output_width,
                    video_height=config.output_height,
                )
                # Build words list from narration for hook finder etc.
                from .subtitle_engine import Word
                words = [
                    Word(text=w.text, start=w.start, end=w.end)
                    for w in self.narration_result.words
                ]
            elif config.use_narration:
                # CRITICAL: use_narration=True ama narration yok = FAIL
                # Original audio subtitle YASAK!
                raise RuntimeError(
                    "Narration zorunlu ama TTS başarısız. Video skip edildi. "
                    "Original audio altyazı yapılmayacak!"
                )
            else:
                # Fallback: Whisper transcription of original audio
                # Sadece use_narration=False ise izinli
                print("  🎤 Using Whisper transcription subtitles")
                words = self.subtitles.transcribe(work_input, language=config.language)
                self.subtitles.group_into_lines(max_words=5, max_duration=3.0)
                ass_path = os.path.splitext(output_path)[0] + '.ass'
                self.subtitles.generate_ass(
                    ass_path,
                    video_width=config.output_width,
                    video_height=config.output_height,
                    use_karaoke=config.use_karaoke
                )

        # ═══════════════════════════════════════════════════════════
        # PHASE 3: COMPOSE
        # ═══════════════════════════════════════════════════════════
        print("\n🎬 PHASE 3/5: COMPOSING")
        print("─" * 50)

        keep_segments = None
        if config.remove_silences and audio_profile.speech_ratio < 0.9:
            keep_segments = self.audio.get_keep_segments(padding=0.08)
            total_kept = sum(e - s for s, e in keep_segments)
            removed = audio_profile.duration - total_kept
            print(f"  ✂️  Silence removal: {audio_profile.duration:.1f}s → {total_kept:.1f}s "
                  f"(-{removed:.1f}s)")
        else:
            print("  ✓ No significant silences to remove")

        hook_segments = None
        if config.enable_hook and words:
            # If Gemini found a hook, use it
            if self.gemini_manifest and self.gemini_manifest.hook_segment:
                gh = self.gemini_manifest.hook_segment
                print(f"  🤖 Gemini hook: {gh.start:.1f}s–{gh.end:.1f}s {gh.emoji}")
                hook_segments = [
                    (gh.start, gh.end),
                    (0.0, gh.start),
                    (gh.end, audio_profile.duration),
                ]
                # Remove empty segments
                hook_segments = [(s, e) for s, e in hook_segments if e - s > 0.1]
                keep_segments = None
            else:
                self.hook_finder = HookFinder(hook_duration=config.hook_duration)
                hook = self.hook_finder.find_hook(
                    words=words,
                    energy_peaks=audio_profile.energy_peaks,
                    duration=audio_profile.duration,
                    language=config.language or 'en'
                )
                if hook:
                    hook_segments = self.hook_finder.generate_hook_structure(
                        hook, audio_profile.duration
                    )
                    keep_segments = None

        # ═══════════════════════════════════════════════════════════
        # PHASE 4: EFFECTS (Emoji Overlays + SFX)
        # ═══════════════════════════════════════════════════════════
        print("\n🎭 PHASE 4/5: EFFECTS")
        print("─" * 50)

        emoji_overlays = None
        sfx_path = None
        out_dir = os.path.dirname(os.path.abspath(output_path))

        if config.add_emojis:
            temp_emoji_dir = os.path.join(out_dir, 'temp_emojis')
            self.emoji_engine = EmojiOverlayEngine(
                output_dir=temp_emoji_dir,
                emoji_size=config.emoji_size,
                max_overlays=config.max_emoji_overlays,
            )

            # v18: Choreography emojis take highest priority
            if self.gemini_manifest and self.gemini_manifest.emoji_choreography:
                emoji_overlays = self.emoji_engine.generate_from_choreography(
                    self.gemini_manifest.emoji_choreography,
                    video_width=config.output_width,
                    video_height=config.output_height,
                )
                if emoji_overlays:
                    print(f"  💃 Choreography emojis: {len(emoji_overlays)} animated overlays")
            # Gemini-directed emojis (basic) are second priority
            elif self.gemini_manifest and self.gemini_manifest.emoji_directives:
                emoji_overlays = self.emoji_engine.generate_from_gemini(
                    self.gemini_manifest.emoji_directives,
                    video_width=config.output_width,
                    video_height=config.output_height,
                )
            elif self.subtitles and self.subtitles.caption_lines:
                emoji_overlays = self.emoji_engine.generate_from_captions(
                    self.subtitles.caption_lines,
                    video_width=config.output_width,
                    video_height=config.output_height,
                    min_interval=3.0,
                )
            else:
                emoji_overlays = self.emoji_engine.generate_periodic_emojis(
                    duration=audio_profile.duration,
                    video_width=config.output_width,
                    video_height=config.output_height,
                )

        if config.add_sfx:
            temp_sfx_dir = os.path.join(out_dir, 'temp_sfx')
            self.sfx_gen = SfxGenerator(output_dir=temp_sfx_dir)

            # Priority 1: AI-directed SFX from JSON metadata (precise timestamps)
            if self.gemini_manifest and self.gemini_manifest.sfx_events:
                # v18: Pass sfx_advanced pitch shift if available
                sfx_advanced = self.gemini_manifest.sfx_advanced if self.gemini_manifest else None
                sfx_events = self.sfx_gen.generate_from_json_metadata(
                    self.gemini_manifest.sfx_events,
                    sfx_advanced=sfx_advanced,
                )
            elif self.subtitles and self.subtitles.caption_lines:
                # Standard mode: SFX from caption sentiments
                sfx_events = self.sfx_gen.generate_from_captions(
                    self.subtitles.caption_lines,
                    energy_peaks=audio_profile.energy_peaks,
                    duration=audio_profile.duration,
                )
            else:
                # Narration mode: cinematic SFX from energy + Gemini segments
                gemini_segs = self.gemini_manifest.segments if self.gemini_manifest else None
                sfx_events = self.sfx_gen.generate_from_energy_and_segments(
                    energy_peaks=audio_profile.energy_peaks,
                    duration=audio_profile.duration,
                    gemini_segments=gemini_segs,
                )

            if sfx_events:
                sfx_path = self.sfx_gen.render_sfx_track(
                    sfx_events, duration=audio_profile.duration
                )

        # ═══════════════════════════════════════════════════════════
        # PHASE 5: RENDER
        # ═══════════════════════════════════════════════════════════
        print("\n🚀 PHASE 5/5: SINGLE-PASS RENDER")
        print("─" * 50)

        pipeline = FFmpegPipeline(
            work_input, output_path,
            output_width=config.output_width,
            output_height=config.output_height
        )

        # Build zoom segments from Gemini data
        zoom_segments = None
        if config.enable_zoom and self.gemini_manifest and self.gemini_manifest.segments:
            zoom_segments = [
                {'start': seg.start, 'end': seg.end, 'zoom': seg.zoom}
                for seg in self.gemini_manifest.segments
                if seg.zoom > 1.02
            ]
            if zoom_segments:
                print(f"  🔍 Gemini zoom: {len(zoom_segments)} zoom zones extracted")

        # Extract visual effects from AI manifest
        ai_visual_effects = None
        if self.gemini_manifest and self.gemini_manifest.visual_effects:
            ai_visual_effects = self.gemini_manifest.visual_effects
            print(f"  ✨ AI visual effects: {len(ai_visual_effects)} effects planned")

        # v18: Build color grade filter
        color_grade_filter = None
        if config.color_grade_preset and config.color_grade_preset != 'none':
            color_grade_filter = build_color_grade_filter(
                preset_name=config.color_grade_preset,
                enable_vignette=config.enable_vignette,
                enable_grain=config.enable_film_grain,
            )
            print(f"  🎨 Color grade: {config.color_grade_preset}")

        # v18: Build text overlay filters
        hook_text_filter = None
        moment_text_filters = None
        if config.enable_text_overlays:
            # --- Placeholder detection patterns (AI returns schema description as text) ---
            _PLACEHOLDER_PATTERNS = [
                "ekranda gösterilecek",
                "ekranda ilk",
                "görünecek metin",
                "gösterilecek metin",
                "metin giriniz",
                "buraya metin",
                "text to display",
                "text here",
            ]

            def _is_placeholder(text: str) -> bool:
                """Return True if text is a schema placeholder, not real content."""
                if not text or not text.strip():
                    return True
                lower = text.strip().lower()
                return any(p in lower for p in _PLACEHOLDER_PATTERNS)

            # --- Hook text (skip if placeholder) ---
            if (config.enable_hook_text and self.gemini_manifest
                    and self.gemini_manifest.hook_engineering):
                he = self.gemini_manifest.hook_engineering
                if he.hook_text and not _is_placeholder(he.hook_text):
                    hook_text_filter = build_hook_text_filter(
                        hook_text=he.hook_text,
                        font_style=he.hook_font_style or 'impact_red',
                        position=he.hook_position or 'top_center',
                        canvas_w=config.output_width,
                        canvas_h=config.output_height,
                    )
                    print(f"  📝 Hook text: \"{he.hook_text}\" ({he.hook_font_style})")
                elif he.hook_text:
                    print(f"  ⚠️  Hook text placeholder atlandı: \"{he.hook_text}\"")

            # --- Moment text overlays ---
            # Filter out AI placeholder texts, then fallback to narration-based overlays
            valid_moments = []
            if (self.gemini_manifest
                    and self.gemini_manifest.text_overlay_moments):
                for m in self.gemini_manifest.text_overlay_moments:
                    if not _is_placeholder(m.text):
                        valid_moments.append(m)
                    else:
                        print(f"  ⚠️  Moment text placeholder atlandı: \"{m.text}\"")

            # If no valid AI moments, generate from narration lines
            if not valid_moments and self.gemini_manifest and self.gemini_manifest.narration_lines:
                from .gemini_analyzer import TextOverlayMoment
                narr = self.gemini_manifest.narration_lines
                video_dur_for_overlay = audio_profile.duration if audio_profile else 15.0

                # Pick 1-2 short impactful phrases from narration
                # Strategy: take the shortest narration line (most punchy), max 6 words
                candidates = []
                for nl in narr:
                    words = nl.text.strip().split()
                    if 2 <= len(words) <= 8 and nl.start > 1.0:
                        candidates.append(nl)

                # Sort by word count (shorter = more impactful), take max 2
                candidates.sort(key=lambda x: len(x.text.split()))
                for nl in candidates[:2]:
                    valid_moments.append(TextOverlayMoment(
                        text=nl.text.strip(),
                        start=nl.start,
                        end=nl.end,
                        position='upper_center',       # orta üst, görseli kapatmaz
                        font_style='neon_white',       # şık, orta boy
                        animation='fade',
                    ))
                if valid_moments:
                    print(f"  📝 Narration'dan {len(valid_moments)} moment text oluşturuldu")

            if valid_moments:
                moment_text_filters = build_moment_text_filters(
                    moments=valid_moments,
                    canvas_w=config.output_width,
                    canvas_h=config.output_height,
                )
                print(f"  📝 Moment texts: {len(valid_moments)} overlays")

            # v18: CTA outro text kaldırıldı — narration zaten CTA içeriyor
            # (subtitle olarak görünüyor, hardcoded CTA ile çakışıyordu)

        result = pipeline.build_and_execute(
            visual=self.visual,
            audio=self.audio,
            keep_segments=keep_segments,
            hook_segments=hook_segments,
            ass_path=ass_path,
            music_path=config.music_path,
            music_volume=config.music_volume,
            color_contrast=config.color_contrast,
            color_saturation=config.color_saturation,
            enable_blur=config.enable_privacy_blur,
            emoji_overlays=emoji_overlays,
            sfx_path=sfx_path,
            sfx_volume=config.sfx_volume,
            narration_path=narration_path,
            narration_volume=config.narration_volume,
            original_audio_volume=config.original_audio_volume,
            zoom_segments=zoom_segments,
            visual_effects=ai_visual_effects,
            crf=config.crf,
            preset=config.preset,
            # v18 additions
            color_grade_filter=color_grade_filter,
            hook_text_filter=hook_text_filter,
            moment_text_filters=moment_text_filters,
            evasion_params=evasion_params,
            enable_capcut_signature=config.enable_stealth and config.enable_capcut_signature,
            eq_preset=config.eq_preset,
            narration_db=config.narration_db,
            original_audio_db=config.original_audio_db,
            music_db=config.music_db,
            sfx_db=config.sfx_db,
            watermark_path=config.watermark_path,
        )

        # ═══════════════════════════════════════════════════════════
        # PHASE 6: v18 POST-PROCESSING
        # ═══════════════════════════════════════════════════════════
        if evasion_params or (config.enable_stealth and config.enable_capcut_signature) or monetization_report:
            print("\n🛡️ PHASE 6: POST-PROCESSING (v18)")
            print("─" * 50)

            # Append dummy atom for fingerprint evasion
            if evasion_params and evasion_params.dummy_atom_size > 0:
                try:
                    append_dummy_atom(result, evasion_params.dummy_atom_size)
                    print(f"  🔒 Dummy atom: {evasion_params.dummy_atom_size}B appended")
                except Exception as e:
                    print(f"  ⚠️  Dummy atom failed: {e}")

            # Generate CapCut project stub
            if config.enable_stealth and config.enable_capcut_signature:
                try:
                    stub_dir = os.path.join(os.path.dirname(os.path.abspath(result)), 'capcut_project')
                    generate_capcut_project_stub(result, stub_dir)
                    print(f"  📦 CapCut project stub: {stub_dir}")
                except Exception as e:
                    print(f"  ⚠️  CapCut stub failed: {e}")

            # Generate YouTube metadata
            if monetization_report and config.enable_monetization_check:
                try:
                    meta_path = generate_youtube_meta(
                        manifest=self.gemini_manifest,
                        report=monetization_report,
                        output_dir=os.path.dirname(os.path.abspath(result)),
                    )
                    print(f"  📋 YouTube meta: {meta_path}")
                except Exception as e:
                    print(f"  ⚠️  YouTube meta failed: {e}")

        # ═══════════════════════════════════════════════════════════
        # PHASE 7: RENAME & COPY TO FINAL DESTINATION
        # ═══════════════════════════════════════════════════════════
        # If YouTube title available, rename output to title-based filename
        # and copy to "erg studio" folder on Desktop
        _yt_raw = (self.gemini_manifest.youtube_title
                   if self.gemini_manifest and self.gemini_manifest.youtube_title
                   else None)
        # Fallback: use input video stem if AI failed to produce a title
        if not _yt_raw:
            _yt_raw = os.path.splitext(os.path.basename(input_path))[0]
        if _yt_raw:
            try:
                import re as _re, shutil as _shutil
                yt_title = _yt_raw
                # Sanitize title for use as filename
                safe_title = _re.sub(r'[<>:"/\\|?*]', '', yt_title)  # Remove illegal chars
                safe_title = safe_title.strip('. ')  # Remove leading/trailing dots/spaces
                if len(safe_title) > 100:
                    safe_title = safe_title[:100].rstrip()

                # Copy to erg studio on Desktop with title as filename
                desktop = os.path.join(os.path.expanduser('~'), 'OneDrive', 'Masaüstü')
                erg_dir = os.path.join(desktop, 'erg studio')
                os.makedirs(erg_dir, exist_ok=True)
                dest_path = os.path.join(erg_dir, f"{safe_title}.mp4")
                _shutil.copy2(result, dest_path)
                print(f"\n📂 FINAL DELIVERY")
                print("─" * 50)
                print(f"  📌 Video adı: {safe_title}.mp4")
                print(f"  📁 Konum: {erg_dir}")
                result = dest_path  # Return the final path
            except Exception as e:
                # HARD FAIL — if copy fails, video never reaches erg studio
                raise RuntimeError(
                    f"Final delivery başarısız — video erg studio'ya kopyalanamadı!\n"
                    f"Neden: {e}"
                ) from e

        # Cleanup
        self.audio.cleanup()
        if self.emoji_engine:
            self.emoji_engine.cleanup()
        if self.sfx_gen:
            self.sfx_gen.cleanup()
        # Cleanup TTS temp files
        tts_temp = os.path.join(os.path.dirname(os.path.abspath(output_path)), 'temp_tts')
        if os.path.isdir(tts_temp):
            import shutil
            try:
                shutil.rmtree(tts_temp)
            except OSError:
                pass
        if work_input != input_path and os.path.exists(work_input):
            try:
                os.remove(work_input)
            except OSError:
                pass

        elapsed = time.time() - t0
        self._print_summary(result, elapsed)
        return result

    def _smart_trim(self, input_path: str, max_dur: float,
                     output_path: str) -> str:
        """
        Select the most engaging segment of `max_dur` seconds using audio energy.
        Returns path to the trimmed temp file.
        """
        import subprocess as sp, json, wave
        import numpy as np

        print(f"\n✂️  SMART TRIM: Selecting best {max_dur:.0f}s from video...")
        print("─" * 50)

        probe = sp.run([
            'ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
            '-of', 'json', input_path
        ], capture_output=True, text=True)
        total = float(json.loads(probe.stdout)['format']['duration'])

        if total <= max_dur + 5:
            print(f"  ✓ Video is already {total:.0f}s — no trim needed")
            return input_path

        # Quick energy scan
        tmp_wav = os.path.splitext(output_path)[0] + '_trim_tmp.wav'
        sp.run([
            'ffmpeg', '-y', '-i', input_path,
            '-vn', '-acodec', 'pcm_s16le', '-ar', '16000', '-ac', '1',
            tmp_wav, '-loglevel', 'quiet'
        ], check=True)

        with wave.open(tmp_wav, 'r') as wf:
            raw = wf.readframes(wf.getnframes())
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            sr = wf.getframerate()
        os.remove(tmp_wav)

        win = int(sr * max_dur)
        hop = int(sr * 5)
        best_start, best_score = 0, 0

        for i in range(0, len(audio) - win, hop):
            seg = audio[i:i + win]
            energy = float(np.mean(seg ** 2))
            speech = float(np.mean((np.abs(seg) > 0.01) & (np.abs(seg) < 0.9)))
            score = energy * (1 + speech)
            if score > best_score:
                best_score = score
                best_start = i

        ss = round(best_start / sr)
        if ss + max_dur > total:
            ss = max(0, int(total - max_dur))

        print(f"  🎯 Best segment: {ss}s → {ss + max_dur:.0f}s (from {total:.0f}s)")

        trimmed = os.path.splitext(output_path)[0] + '_trim_src.mp4'
        sp.run([
            'ffmpeg', '-y', '-ss', str(ss), '-i', input_path,
            '-t', str(max_dur), '-c', 'copy',
            '-avoid_negative_ts', 'make_zero',
            trimmed, '-loglevel', 'quiet'
        ], check=True)

        sz = os.path.getsize(trimmed) / (1024 * 1024)
        print(f"  ✓ Trimmed {sz:.1f} MB extracted")
        return trimmed

    def _print_banner(self, input_path: str, output_path: str, preset: str):
        print("\n" + "╔" + "═" * 60 + "╗")
        print("║" + " 🎬 VIRAL AUTO EDITOR — 16:9 → 9:16 Transformer".center(60) + "║")
        print("║" + f" Preset: {preset.upper()}".center(60) + "║")
        print("╚" + "═" * 60 + "╝")
        print(f"\n  📁 Input:  {os.path.basename(input_path)}")
        print(f"  📁 Output: {os.path.basename(output_path)}")

    def _print_summary(self, output_path: str, elapsed: float):
        size = os.path.getsize(output_path) / (1024 * 1024)
        print(f"\n{'═' * 62}")
        print(f"  ✅ VIRAL EDIT COMPLETE")
        print(f"  📁 Output: {output_path}")
        print(f"  ⏱️  Time:   {elapsed:.1f}s")
        print(f"  💾 Size:   {size:.1f} MB")
        print(f"{'═' * 62}\n")
