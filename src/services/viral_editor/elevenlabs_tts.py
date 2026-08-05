# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
ElevenLabs TTS Engine — Multi-Key Rotation + Azure Fallback

Converts AI narration script into speech using ElevenLabs API.
Uses eleven_multilingual_v2 model for high-quality Turkish speech.

Features:
  - 6 API keys loaded from api/secrets.json with smart rotation
  - Auto credit check: skip keys with <200 chars remaining
  - 402/429/quota errors → rotate to next key automatically
  - Azure TTS as last-resort fallback after all ElevenLabs keys exhausted
  - Character-level timestamps via /with-timestamps endpoint
  - Word boundary extraction from character alignment
  - Same NarrationResult interface as AzureTTS (drop-in replacement)
"""

import os
import re
import json
import base64
import subprocess
import requests
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from pathlib import Path


def strip_emojis(text: str) -> str:
    """Remove all emoji characters from text for clean TTS input."""
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"
        "\U0001F300-\U0001F5FF"
        "\U0001F680-\U0001F6FF"
        "\U0001F1E0-\U0001F1FF"
        "\U00002702-\U000027B0"
        "\U000024C2-\U0001F251"
        "\U0001F900-\U0001F9FF"
        "\U0001FA00-\U0001FA6F"
        "\U0001FA70-\U0001FAFF"
        "\U00002600-\U000026FF"
        "\U0000FE00-\U0000FE0F"
        "\U0000200D"
        "\U00002B50-\U00002B55"
        "\U0000203C-\U00003299"
        "]+", flags=re.UNICODE
    )
    cleaned = emoji_pattern.sub('', text)
    return re.sub(r'\s+', ' ', cleaned).strip()


# ─── TTS SAFETY: Number-to-text & abbreviation expansion (Turkish) ──

_TR_NUMBERS = {
    '0': 'sıfır', '1': 'bir', '2': 'iki', '3': 'üç', '4': 'dört',
    '5': 'beş', '6': 'altı', '7': 'yedi', '8': 'sekiz', '9': 'dokuz',
    '10': 'on', '11': 'on bir', '12': 'on iki', '13': 'on üç',
    '20': 'yirmi', '30': 'otuz', '40': 'kırk', '50': 'elli',
    '60': 'altmış', '70': 'yetmiş', '80': 'seksen', '90': 'doksan',
    '100': 'yüz', '1000': 'bin', '1000000': 'milyon',
}

_TR_ABBREVIATIONS = {
    'vs': 've benzeri',
    'vb': 've benzeri',
    'vs.': 've benzeri',
    'vb.': 've benzeri',
    'Hz.': 'hazretleri',
    'Prof.': 'profesör',
    'Dr.': 'doktor',
    'Doç.': 'doçent',
    'Yrd.': 'yardımcı',
    'km': 'kilometre',
    'cm': 'santimetre',
    'mm': 'milimetre',
    'kg': 'kilogram',
    'mg': 'miligram',
    'NASA': 'Nasa',
    'DNA': 'di en ey',
    'FBI': 'ef bi ay',
    'CIA': 'si ay ey',
    'ABD': 'a be de',
    'AB': 'avrupa birliği',
}


def _number_to_turkish(num_str: str) -> str:
    """Convert a number string to Turkish words."""
    # Direct lookup for small numbers
    if num_str in _TR_NUMBERS:
        return _TR_NUMBERS[num_str]

    try:
        n = int(num_str)
    except ValueError:
        return num_str

    if n < 0:
        return 'eksi ' + _number_to_turkish(str(-n))

    if n < 10:
        return _TR_NUMBERS.get(str(n), num_str)
    elif n < 100:
        tens = (n // 10) * 10
        ones = n % 10
        result = _TR_NUMBERS.get(str(tens), '')
        if ones:
            result += ' ' + _TR_NUMBERS.get(str(ones), '')
        return result.strip()
    elif n < 1000:
        hundreds = n // 100
        remainder = n % 100
        if hundreds == 1:
            result = 'yüz'
        else:
            result = _TR_NUMBERS.get(str(hundreds), '') + ' yüz'
        if remainder:
            result += ' ' + _number_to_turkish(str(remainder))
        return result.strip()
    elif n < 1000000:
        thousands = n // 1000
        remainder = n % 1000
        if thousands == 1:
            result = 'bin'
        else:
            result = _number_to_turkish(str(thousands)) + ' bin'
        if remainder:
            result += ' ' + _number_to_turkish(str(remainder))
        return result.strip()
    elif n < 1000000000:
        millions = n // 1000000
        remainder = n % 1000000
        result = _number_to_turkish(str(millions)) + ' milyon'
        if remainder:
            result += ' ' + _number_to_turkish(str(remainder))
        return result.strip()
    else:
        billions = n // 1000000000
        remainder = n % 1000000000
        result = _number_to_turkish(str(billions)) + ' milyar'
        if remainder:
            result += ' ' + _number_to_turkish(str(remainder))
        return result.strip()


def sanitize_for_tts(text: str) -> str:
    """
    Full TTS safety sanitization pipeline:
      1. Strip emojis
      2. Remove brackets, parentheses, special chars
      3. Convert numbers to Turkish words
      4. Expand abbreviations
      5. Ensure proper punctuation for natural pauses
      6. Clean up whitespace
    """
    # Step 1: Strip emojis
    text = strip_emojis(text)

    # Step 2: Remove brackets, parentheses, markdown, special chars
    text = re.sub(r'[\[\](){}*_~`#|<>]', '', text)
    text = re.sub(r'["""]', '', text)

    # Step 3: Expand abbreviations (case-sensitive for some)
    for abbr, expansion in _TR_ABBREVIATIONS.items():
        # Word boundary match
        pattern = re.escape(abbr)
        text = re.sub(r'\b' + pattern + r'\b', expansion, text)

    # Step 4: Convert standalone numbers to Turkish words
    def _replace_number(match):
        num = match.group(0)
        if len(num) > 12:  # Too large, keep as-is
            return num
        return _number_to_turkish(num)

    text = re.sub(r'\b\d+\b', _replace_number, text)

    # Step 5: Ensure sentence ends with punctuation (helps TTS pace naturally)
    text = text.strip()
    if text and text[-1] not in '.!?…,;:':
        text += '.'

    # Step 6: Clean up whitespace and punctuation
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'\s([.,!?;:])', r'\1', text)  # Remove space before punctuation
    # Ensure space AFTER commas/periods (TTS reads "word,word" as one blob)
    text = re.sub(r'([.,;:!?])([A-Za-zÇçĞğİıÖöŞşÜü])', r'\1 \2', text)
    text = text.strip()

    return text


# ─── Shared dataclasses (same as azure_tts.py) ──────────────────
@dataclass
class SpokenWord:
    text: str
    start: float
    end: float

@dataclass
class NarrationResult:
    audio_path: str
    duration: float
    words: List[SpokenWord] = field(default_factory=list)
    lines: List[dict] = field(default_factory=list)


# ─── ElevenLabs constants ───────────────────────────────────────
ELEVENLABS_VOICES = {
    'eric':    'cjVigY5qzO86Huf0OWal',   # Smooth, Trustworthy — DEFAULT
    'brian':   'nPczCjzI2devNBz1zQrb',   # Deep, Resonant, Comforting
    'george':  'JBFqnCBsd6RMkjVDRZzb',   # Warm, Captivating Storyteller
    'daniel':  'onwK4e9ZLuTAKqWW03F9',   # Steady Broadcaster
    'liam':    'TX3LPaxmHKxFdv7VOQHJ',   # Energetic, Social Media
    'charlie': 'IKne3meq5aSn9XLyUdCD',   # Deep, Confident, Energetic
}

DEFAULT_VOICE = 'eric'

# Minimum characters remaining to consider a key usable
MIN_CREDITS_THRESHOLD = 200


class KeyRotationError(Exception):
    """Raised when an API key should be rotated (401/402/429/quota exceeded)."""
    pass


def _find_secrets_json() -> str:
    """Locate api/secrets.json relative to this module or workspace root."""
    here = Path(__file__).resolve().parent
    candidate = here.parent / 'api' / 'secrets.json'
    if candidate.exists():
        return str(candidate)
    candidate = Path.cwd() / 'api' / 'secrets.json'
    if candidate.exists():
        return str(candidate)
    return ''


def load_elevenlabs_keys() -> List[str]:
    """Load ElevenLabs API keys from api/secrets.json."""
    path = _find_secrets_json()
    if not path:
        return []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        keys = data.get('elevenlabs', [])
        return [k for k in keys if isinstance(k, str) and k.startswith('sk_')]
    except Exception:
        return []


def load_azure_tts_config() -> dict:
    """Load Azure TTS config from api/secrets.json."""
    path = _find_secrets_json()
    if not path:
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data.get('azure_tts', {})
    except Exception:
        return {}


def check_key_credits(api_key: str) -> Tuple[int, int, str]:
    """
    Check subscription credits for an ElevenLabs API key.
    Returns: (remaining_chars, total_limit, tier)
    """
    try:
        r = requests.get(
            'https://api.elevenlabs.io/v1/user/subscription',
            headers={'xi-api-key': api_key},
            timeout=8,
        )
        if r.ok:
            s = r.json()
            used = s.get('character_count', 0)
            limit = s.get('character_limit', 0)
            tier = s.get('tier', 'unknown')
            return (limit - used, limit, tier)
    except Exception:
        pass
    return (0, 0, 'error')


class ElevenLabsTTS:
    """ElevenLabs Text-to-Speech engine with key rotation + Azure fallback."""

    def __init__(self, voice: str = None, api_key: str = None):
        """
        Initialize ElevenLabs TTS.

        Args:
            voice: Voice name (eric, brian, george, etc.) or voice ID
            api_key: Single API key override (bypasses rotation)
        """
        self.voice_id = ELEVENLABS_VOICES.get(
            voice or DEFAULT_VOICE,
            voice or ELEVENLABS_VOICES[DEFAULT_VOICE]
        )
        self.model_id = 'eleven_multilingual_v2'
        self.voice_settings = {
            'stability': 0.65,          # Higher = more consistent pacing, less rushed
            'similarity_boost': 0.80,    # Stronger voice identity
            'style': 0.15,               # Slight expressiveness for natural inflection
            'use_speaker_boost': True,
        }

        # Load keys: single override or rotation pool from secrets.json
        if api_key:
            self._keys = [api_key]
        else:
            self._keys = load_elevenlabs_keys()

        self._current_key_idx = 0
        self._failed_keys = set()  # keys that failed during this session

        # Azure fallback config
        self._azure_config = load_azure_tts_config()
        self._using_azure_fallback = False

        if self._keys:
            print(f"  🔑 ElevenLabs: {len(self._keys)} API keys loaded")
        else:
            print(f"  ⚠️  No ElevenLabs keys found — will use Azure fallback")

    def _get_active_key(self) -> Optional[str]:
        """Get next usable API key, skipping failed ones."""
        if not self._keys:
            return None

        for _ in range(len(self._keys)):
            key = self._keys[self._current_key_idx]
            if key not in self._failed_keys:
                return key
            self._current_key_idx = (self._current_key_idx + 1) % len(self._keys)

        return None  # All keys failed

    def _rotate_key(self, failed_key: str, reason: str):
        """Mark a key as failed and rotate to next."""
        self._failed_keys.add(failed_key)
        short = f"{failed_key[:12]}...{failed_key[-6:]}"
        remaining = len(self._keys) - len(self._failed_keys)
        print(f"  🔄 Key {short} failed ({reason}) — {remaining} keys remaining")
        self._current_key_idx = (self._current_key_idx + 1) % len(self._keys)

    def _check_and_select_key(self) -> Optional[str]:
        """
        Smart key selection: check credits first, pick best available key.
        Falls back to simple rotation if credit check is slow.
        """
        key = self._get_active_key()
        if not key:
            return None

        # Quick credit check on current key
        remaining, limit, tier = check_key_credits(key)
        short = f"{key[:12]}...{key[-6:]}"

        if remaining < MIN_CREDITS_THRESHOLD:
            print(f"  ⚠️  Key {short}: only {remaining}/{limit} chars — rotating")
            self._rotate_key(key, f"low credits ({remaining})")
            return self._get_active_key()

        print(f"  🔑 Using {short} ({remaining:,}/{limit:,} chars, {tier})")
        return key

    def synthesize_narration(self,
                              narration_lines: list,
                              output_dir: str,
                              voice: str = None,
                              target_duration: float = None) -> NarrationResult:
        """
        Synthesize the full narration script line-by-line.

        Tries ElevenLabs keys with rotation, falls back to Azure TTS.

        Returns:
            NarrationResult with audio path and word timestamps
        """
        print("\n  🎙️ ElevenLabs TTS Narration Synthesis (Multi-Key)")
        print("  " + "─" * 48)

        if voice:
            self.voice_id = ELEVENLABS_VOICES.get(voice, self.voice_id)

        os.makedirs(output_dir, exist_ok=True)

        # NOT: Buffer artık auto_editor'da uygulanıyor (video_duration - 2.0)
        # Burada ekstra çıkarmıyoruz, yoksa çift düşürme olur
        effective_target = target_duration if target_duration else None

        line_audio_files = []
        line_gaps = []            # per-line breathing gap durations
        all_words = []
        all_line_info = []
        running_offset = 0.0

        # Emotion-based gap: dramatic/serious lines get longer pauses before them
        _EMOTION_GAP = {
            'dramatic': 0.45,
            'serious': 0.40,
            'excited': 0.25,
            'calm': 0.30,
            'cheerful': 0.25,
        }
        _DEFAULT_GAP = 0.30  # baseline breathing pause between lines

        for i, line in enumerate(narration_lines):
            clean_text = sanitize_for_tts(line.text)
            if not clean_text.strip():
                continue

            label = f"{clean_text[:50]}..." if len(clean_text) > 50 else clean_text
            print(f"  📢 Line {i+1}/{len(narration_lines)}: \"{label}\"")

            mp3_path = os.path.join(output_dir, f'line_{i:03d}.mp3')
            wav_path = os.path.join(output_dir, f'line_{i:03d}.wav')

            words_in_line = self._synthesize_line_with_rotation(clean_text, mp3_path)

            if words_in_line is None:
                # All ElevenLabs keys failed — try Azure fallback
                if not self._using_azure_fallback:
                    print(f"\n  🔄 ALL ElevenLabs keys exhausted — switching to Azure TTS")
                    return self._azure_fallback(narration_lines, output_dir, voice, target_duration)
                else:
                    print(f"  ⚠️  TTS failed for line {i+1}, skipping")
                    continue

            # Convert MP3 → WAV (44.1kHz mono — matches FFmpeg pipeline rate)
            subprocess.run([
                'ffmpeg', '-y', '-i', mp3_path,
                '-acodec', 'pcm_s16le', '-ar', '44100', '-ac', '1',
                wav_path, '-loglevel', 'quiet'
            ], check=True)
            os.remove(mp3_path)

            wav_dur = self._get_wav_duration(wav_path)

            # Offset word timestamps by running position
            for w in words_in_line:
                w.start += running_offset
                w.end += running_offset
                all_words.append(w)

            # Use TTS-sanitized text for subtitle display so subtitles
            # match exactly what is spoken (user request: "seste neyse altyazıda o yazsın").
            # This also ensures word count matches SpokenWord list for karaoke sync.
            _display_text = clean_text

            all_line_info.append({
                'text': _display_text,
                'start': running_offset,
                'end': running_offset + wav_dur,
                'emotion': line.emotion,
            })

            line_audio_files.append(wav_path)

            # Determine gap AFTER this line based on NEXT line's emotion
            next_emotion = narration_lines[i + 1].emotion if i + 1 < len(narration_lines) else 'calm'
            gap = _EMOTION_GAP.get(next_emotion, _DEFAULT_GAP)
            line_gaps.append(gap)
            running_offset += wav_dur + gap

        if not line_audio_files:
            raise RuntimeError("No TTS audio was generated")

        # Concatenate all line WAVs with per-line breathing gaps
        final_path = os.path.join(output_dir, 'narration_full.wav')
        self._concat_wavs(line_audio_files, final_path, gaps=line_gaps)

        raw_dur = self._get_wav_duration(final_path)
        print(f"  📏 Raw narration: {raw_dur:.1f}s")

        # ─── SPEED ADJUSTMENT ────────────────────────────────────
        if effective_target and raw_dur > effective_target * 1.01:
            speed_factor = raw_dur / effective_target
            speed_factor = min(speed_factor, 1.15)  # max 15% speedup to keep voice natural
            print(f"  ⚡ Speed adjust: {speed_factor:.2f}x "
                  f"(fitting {raw_dur:.1f}s → {effective_target:.1f}s)")

            adjusted_path = os.path.join(output_dir, 'narration_adjusted.wav')
            subprocess.run([
                'ffmpeg', '-y', '-i', final_path,
                '-filter:a', f'atempo={speed_factor:.4f}',
                '-acodec', 'pcm_s16le', '-ar', '44100', '-ac', '1',
                adjusted_path, '-loglevel', 'quiet'
            ], check=True)

            os.replace(adjusted_path, final_path)
            adjusted_dur = self._get_wav_duration(final_path)
            print(f"  ✅ Adjusted narration: {adjusted_dur:.1f}s")

            for w in all_words:
                w.start /= speed_factor
                w.end /= speed_factor
            for li in all_line_info:
                li['start'] /= speed_factor
                li['end'] /= speed_factor

            raw_dur = adjusted_dur

        elif effective_target and raw_dur < effective_target * 0.95:
            print(f"  ✅ Narration {raw_dur:.1f}s fits in {effective_target:.1f}s target")

        # ─── HARD-TRIM IF STILL TOO LONG ─────────────────────────
        if effective_target and raw_dur > effective_target * 1.02:
            print(f"  ✂️  Hard-trimming {raw_dur:.1f}s → {effective_target:.1f}s")
            trimmed_path = os.path.join(output_dir, 'narration_trimmed.wav')
            subprocess.run([
                'ffmpeg', '-y', '-i', final_path,
                '-t', f'{effective_target:.3f}',
                '-acodec', 'pcm_s16le', '-ar', '44100', '-ac', '1',
                trimmed_path, '-loglevel', 'quiet'
            ], check=True)
            os.replace(trimmed_path, final_path)
            raw_dur = self._get_wav_duration(final_path)

            all_words = [w for w in all_words if w.start < effective_target]
            for w in all_words:
                w.end = min(w.end, effective_target)

            all_line_info = [li for li in all_line_info if li['start'] < effective_target]
            for li in all_line_info:
                li['end'] = min(li['end'], effective_target)

            print(f"  ✅ Trimmed: {raw_dur:.1f}s ({len(all_words)} words, {len(all_line_info)} lines)")

        total_dur = raw_dur
        print(f"  ✅ Narration synthesized: {total_dur:.1f}s ({len(all_words)} words)")
        if effective_target:
            print(f"  ⏱️  Duration: {total_dur:.1f}s (video: {target_duration:.1f}s)")

        # Cleanup individual line files
        for f in line_audio_files:
            try:
                os.remove(f)
            except OSError:
                pass

        return NarrationResult(
            audio_path=final_path,
            duration=total_dur,
            words=all_words,
            lines=all_line_info,
        )

    def _synthesize_line_with_rotation(self, text: str, output_path: str) -> Optional[List[SpokenWord]]:
        """
        Synthesize one line, rotating through keys on failure.
        Returns word list on success, None if ALL keys exhausted.
        """
        first_attempt = True
        attempts = 0
        max_attempts = len(self._keys) + 1

        while attempts < max_attempts:
            key = self._check_and_select_key() if first_attempt else self._get_active_key()
            first_attempt = False
            if key is None:
                return None

            try:
                return self._synthesize_line(text, output_path, key)
            except KeyRotationError as e:
                self._rotate_key(key, str(e))
                attempts += 1
            except Exception as e:
                self._rotate_key(key, str(e))
                attempts += 1

        return None

    def _synthesize_line(self, text: str, output_path: str, api_key: str) -> List[SpokenWord]:
        """
        Synthesize a single line with ElevenLabs /with-timestamps endpoint.
        Raises KeyRotationError for 401/402/429 to trigger key rotation.
        """
        url = f'https://api.elevenlabs.io/v1/text-to-speech/{self.voice_id}/with-timestamps'

        resp = requests.post(
            url,
            headers={
                'xi-api-key': api_key,
                'Content-Type': 'application/json',
            },
            json={
                'text': text,
                'model_id': self.model_id,
                'voice_settings': self.voice_settings,
            },
            timeout=15,
        )

        # Check for rotation-worthy errors
        if resp.status_code in (401, 402, 429):
            raise KeyRotationError(f"HTTP {resp.status_code}")
        if resp.status_code == 403:
            raise KeyRotationError("permission denied")
        if not resp.ok:
            raise RuntimeError(f"ElevenLabs API error ({resp.status_code}): {resp.text[:200]}")

        data = resp.json()

        # Save audio (base64 MP3)
        audio_b64 = data.get('audio_base64', '')
        if not audio_b64:
            raise RuntimeError("No audio_base64 in response")

        audio_bytes = base64.b64decode(audio_b64)
        with open(output_path, 'wb') as f:
            f.write(audio_bytes)

        # Extract word-level timestamps
        alignment = data.get('alignment', {})
        chars = alignment.get('characters', [])
        starts = alignment.get('character_start_times_seconds', [])
        ends = alignment.get('character_end_times_seconds', [])

        return self._chars_to_words(chars, starts, ends)

    def _azure_fallback(self, narration_lines, output_dir, voice, target_duration) -> NarrationResult:
        """Fall back to Azure TTS when all ElevenLabs keys are exhausted."""
        from .azure_tts import AzureTTS

        azure_key = self._azure_config.get('key', '')

        if not azure_key:
            raise RuntimeError("All ElevenLabs keys exhausted AND no Azure TTS key configured")

        azure_region = self._azure_config.get('region', 'switzerlandnorth')
        print(f"  🎙️ Azure TTS Fallback (region: {azure_region})")
        print("  " + "─" * 48)

        tts = AzureTTS(
            api_key=azure_key,
            voice='male',
        )

        return tts.synthesize_narration(
            narration_lines=narration_lines,
            output_dir=output_dir,
            target_duration=target_duration,
        )

    def _chars_to_words(self, chars: list, starts: list, ends: list) -> List[SpokenWord]:
        """Convert character-level alignment to word-level SpokenWord list."""
        if not chars or not starts or not ends:
            return []

        words = []
        current_word = ''
        word_start = 0.0

        for i, ch in enumerate(chars):
            if ch == ' ':
                if current_word:
                    word_end = ends[i - 1] if i > 0 else starts[i]
                    words.append(SpokenWord(
                        text=current_word,
                        start=word_start,
                        end=word_end,
                    ))
                    current_word = ''
            else:
                if not current_word:
                    word_start = starts[i] if i < len(starts) else 0
                current_word += ch

        # Last word
        if current_word:
            word_end = ends[-1] if ends else word_start + 0.3
            words.append(SpokenWord(
                text=current_word,
                start=word_start,
                end=word_end,
            ))

        return words

    def _get_wav_duration(self, path: str) -> float:
        """Get WAV file duration in seconds."""
        try:
            import wave
            with wave.open(path, 'r') as wf:
                return wf.getnframes() / wf.getframerate()
        except Exception:
            size = os.path.getsize(path)
            return max(0.1, (size - 44) / 48000)

    def _concat_wavs(self, wav_files: list, output_path: str, gap: float = 0.30, gaps: list = None):
        """Concatenate WAV files with silence gaps using FFmpeg.
        
        Args:
            gaps: Per-line gap durations (list). If provided, uses variable gaps.
                  gaps[i] is the silence AFTER wav_files[i].
            gap: Fallback fixed gap if gaps list not provided.
        """
        if len(wav_files) == 1:
            import shutil
            shutil.copy2(wav_files[0], output_path)
            return

        list_path = output_path + '.concat.txt'
        silence_dir = os.path.dirname(output_path)

        # Pre-generate silence files for each unique gap duration
        unique_gaps = set(gaps) if gaps else {gap}
        silence_files = {}
        for g in unique_gaps:
            g_ms = int(g * 1000)
            sil_path = os.path.join(silence_dir, f'silence_{g_ms}ms.wav')
            subprocess.run([
                'ffmpeg', '-y', '-f', 'lavfi', '-i',
                f'anullsrc=r=44100:cl=mono:d={g}',
                '-acodec', 'pcm_s16le', sil_path,
                '-loglevel', 'quiet'
            ], check=True)
            silence_files[g] = sil_path

        with open(list_path, 'w', encoding='utf-8') as f:
            for i, wav in enumerate(wav_files):
                safe = wav.replace('\\', '/').replace("'", "'\\''")
                f.write(f"file '{safe}'\n")
                if i < len(wav_files) - 1:
                    g = (gaps[i] if gaps and i < len(gaps) else gap)
                    sil = silence_files[g]
                    safe_sil = sil.replace('\\', '/').replace("'", "'\\''")
                    f.write(f"file '{safe_sil}'\n")

        subprocess.run([
            'ffmpeg', '-y', '-f', 'concat', '-safe', '0',
            '-i', list_path,
            '-acodec', 'pcm_s16le', '-ar', '44100', '-ac', '1',
            output_path, '-loglevel', 'quiet'
        ], check=True)

        try:
            os.remove(list_path)
        except OSError:
            pass
        for sil in silence_files.values():
            try:
                os.remove(sil)
            except OSError:
                pass

    def cleanup(self, output_dir: str):
        """Remove temp TTS files."""
        import shutil
        if os.path.exists(output_dir):
            shutil.rmtree(output_dir, ignore_errors=True)
