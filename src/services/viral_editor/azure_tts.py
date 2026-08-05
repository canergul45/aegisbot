# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Azure TTS Engine — Professional Narration Voiceover

Converts Gemini's narration script into speech using
Azure Cognitive Services Speech SDK (REST API fallback).

Features:
  - Turkish male/female voice selection
  - Word-level timestamp extraction via SSML + Viseme
  - Outputs WAV audio + word timestamps for subtitle sync
  - Per-line emotion hints (excited, dramatic, sad, etc.)
"""

import os
import json
import re
import time
import struct
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


def strip_emojis(text: str) -> str:
    """Remove all emoji characters from text for clean TTS input."""
    # Comprehensive emoji regex pattern
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"  # emoticons
        "\U0001F300-\U0001F5FF"  # symbols & pictographs
        "\U0001F680-\U0001F6FF"  # transport & map
        "\U0001F1E0-\U0001F1FF"  # flags
        "\U00002702-\U000027B0"  # dingbats
        "\U000024C2-\U0001F251"  # enclosed characters
        "\U0001F900-\U0001F9FF"  # supplemental symbols
        "\U0001FA00-\U0001FA6F"  # chess symbols
        "\U0001FA70-\U0001FAFF"  # symbols extended-A
        "\U00002600-\U000026FF"  # misc symbols
        "\U0000FE00-\U0000FE0F"  # variation selectors
        "\U0000200D"              # zero width joiner
        "\U00002B50-\U00002B55"  # stars
        "\U0000203C-\U00003299"  # CJK symbols
        "]+", flags=re.UNICODE
    )
    cleaned = emoji_pattern.sub('', text)
    # Clean up extra spaces
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


# Azure Speech constants
AZURE_SPEECH_KEY = os.environ.get("AZURE_SPEECH_KEY", "")
AZURE_REGION = "switzerlandnorth"
AZURE_ENDPOINT = f"https://{AZURE_REGION}.tts.speech.microsoft.com/cognitiveservices/v1"

# Turkish voices
TURKISH_VOICES = {
    'male':       'tr-TR-AhmetNeural',
    'male_deep':  'tr-TR-AhmetNeural',   # Same voice, deeper prosody
    'female':     'tr-TR-EmelNeural',
}


@dataclass
class SpokenWord:
    """A word with its timing from TTS"""
    text: str
    start: float       # seconds
    end: float          # seconds


@dataclass
class NarrationResult:
    """Result of TTS synthesis"""
    audio_path: str                            # Path to the WAV file
    duration: float                            # Total audio duration in seconds
    words: List[SpokenWord] = field(default_factory=list)
    lines: List[dict] = field(default_factory=list)  # [{text, start, end}, ...]


class AzureTTS:
    """
    Azure Text-to-Speech engine.
    Synthesizes narration text line-by-line and concatenates.
    Extracts word-level timestamps for subtitle generation.
    """

    def __init__(self,
                 api_key: str = AZURE_SPEECH_KEY,
                 region: str = AZURE_REGION,
                 voice: str = 'male_deep',
                 rate: str = '-5%',
                 pitch: str = '-8Hz'):
        self.api_key = api_key
        self.region = region
        self.voice_name = TURKISH_VOICES.get(voice, TURKISH_VOICES['male'])
        self.rate = rate
        self.pitch = pitch
        self.endpoint = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"

    def synthesize_narration(self,
                              narration_lines: list,
                              output_dir: str,
                              voice: str = None,
                              target_duration: float = None) -> NarrationResult:
        """
        Synthesize the full narration script line-by-line.
        
        Args:
            narration_lines: List of NarrationLine objects with .text, .start, .end, .emotion
            output_dir: Directory to save WAV files
            voice: Override voice ('male' or 'female')
            target_duration: Target total duration in seconds (video length).
                            If set, narration speed is adjusted to fit.
        
        Returns:
            NarrationResult with audio path and word timestamps
        """
        print("\n  🎙️ Azure TTS Narration Synthesis")
        print("  " + "─" * 48)

        if voice:
            self.voice_name = TURKISH_VOICES.get(voice, self.voice_name)

        os.makedirs(output_dir, exist_ok=True)

        # Reserve 2s silence buffer at end of video
        effective_target = (target_duration - 2.0) if target_duration else None

        # First pass: synthesize all lines at FIXED speed (no atempo later)
        line_audio_files = []
        all_words = []
        all_line_info = []
        running_offset = 0.0
        gap = 0.15  # fixed short gap between lines

        for i, line in enumerate(narration_lines):
            clean_text = strip_emojis(line.text)
            if not clean_text.strip():
                continue

            print(f"  📢 Line {i+1}/{len(narration_lines)}: \"{clean_text[:50]}...\"" 
                  if len(clean_text) > 50 else f"  📢 Line {i+1}/{len(narration_lines)}: \"{clean_text}\"")

            # Build SSML for this line
            ssml = self._build_ssml(clean_text, emotion=line.emotion)
            
            # Synthesize
            wav_path = os.path.join(output_dir, f'narration_line_{i:03d}.wav')
            try:
                self._synthesize_to_file(ssml, wav_path)
            except Exception as e:
                print(f"  ⚠️  TTS failed for line {i+1}: {e}")
                continue

            # Get duration of this WAV
            wav_dur = self._get_wav_duration(wav_path)

            # Record word-level info (approximate: split by words, distribute evenly)
            words_in_line = clean_text.split()
            if words_in_line:
                word_dur = wav_dur / len(words_in_line)
                for j, w in enumerate(words_in_line):
                    ws = running_offset + j * word_dur
                    we = ws + word_dur
                    all_words.append(SpokenWord(text=w, start=ws, end=we))

            all_line_info.append({
                'text': clean_text,
                'start': running_offset,
                'end': running_offset + wav_dur,
                'emotion': line.emotion,
            })

            line_audio_files.append(wav_path)
            running_offset += wav_dur + gap

        if not line_audio_files:
            raise RuntimeError("No TTS audio was generated")

        # Concatenate all line WAV files into one with fixed gaps
        final_path = os.path.join(output_dir, 'narration_full.wav')
        self._concat_wavs(line_audio_files, final_path, gap=gap)

        raw_dur = self._get_wav_duration(final_path)
        print(f"  📏 Raw narration: {raw_dur:.1f}s")

        # ─── STABLE SPEED ADJUSTMENT ─────────────────────────────
        # Single, consistent atempo — no fluctuation, no per-line adjustment.
        # If narration is longer than target, apply ONE global speedup (max 1.25x).
        # If narration is shorter, pad with silence at the end.

        if effective_target and raw_dur > effective_target * 1.01:
            speed_factor = raw_dur / effective_target
            speed_factor = min(speed_factor, 1.20)  # max 20% speedup — keeps natural voice quality
            print(f"  ⚡ Stable speed: {speed_factor:.2f}x "
                  f"(fitting {raw_dur:.1f}s → {effective_target:.1f}s)")

            adjusted_path = os.path.join(output_dir, 'narration_adjusted.wav')
            import subprocess
            subprocess.run([
                'ffmpeg', '-y', '-i', final_path,
                '-filter:a', f'atempo={speed_factor:.4f}',
                '-acodec', 'pcm_s16le', '-ar', '24000', '-ac', '1',
                adjusted_path, '-loglevel', 'quiet'
            ], check=True)

            os.replace(adjusted_path, final_path)
            adjusted_dur = self._get_wav_duration(final_path)
            print(f"  ✅ Adjusted narration: {adjusted_dur:.1f}s")

            # Scale all timestamps uniformly
            for w in all_words:
                w.start /= speed_factor
                w.end /= speed_factor
            for li in all_line_info:
                li['start'] /= speed_factor
                li['end'] /= speed_factor

            raw_dur = adjusted_dur

        elif effective_target and raw_dur < effective_target * 0.95:
            # Narration is shorter — no speed change, silence pads naturally
            print(f"  ✅ Narration {raw_dur:.1f}s fits within {effective_target:.1f}s target")

        # ─── HARD-TRIM IF STILL TOO LONG ─────────────────────────
        # If atempo cap prevented full fit, hard-trim audio to exact target
        # and clip all timestamps. This guarantees perfect sync and clean
        # 2-second silence at video end.
        if effective_target and raw_dur > effective_target * 1.02:
            print(f"  ✂️  Hard-trimming {raw_dur:.1f}s → {effective_target:.1f}s")
            import subprocess as _sp
            trimmed_path = os.path.join(output_dir, 'narration_trimmed.wav')
            _sp.run([
                'ffmpeg', '-y', '-i', final_path,
                '-t', f'{effective_target:.3f}',
                '-acodec', 'pcm_s16le', '-ar', '24000', '-ac', '1',
                trimmed_path, '-loglevel', 'quiet'
            ], check=True)
            os.replace(trimmed_path, final_path)
            raw_dur = self._get_wav_duration(final_path)

            # Clip word timestamps to fit within effective_target
            all_words = [w for w in all_words if w.start < effective_target]
            for w in all_words:
                w.end = min(w.end, effective_target)

            # Clip line timestamps and drop lines that start past the trim
            all_line_info = [li for li in all_line_info if li['start'] < effective_target]
            for li in all_line_info:
                li['end'] = min(li['end'], effective_target)

            print(f"  ✅ Trimmed narration: {raw_dur:.1f}s ({len(all_words)} words, {len(all_line_info)} lines)")

        total_dur = raw_dur
        print(f"  ✅ Narration synthesized: {total_dur:.1f}s ({len(all_words)} words)")
        if effective_target:
            print(f"  ⏱️  Duration: {total_dur:.1f}s (video: {target_duration:.1f}s)")

        # Cleanup individual files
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

    def _build_ssml(self, text: str, emotion: str = 'neutral') -> str:
        """Build SSML with emotion-appropriate prosody.
        
        IMPORTANT: All emotions use the SAME speaking rate to prevent
        speed fluctuations between lines. Emotions are differentiated
        only through pitch variation.
        """
        # UNIFORM VOICE: ALL emotions use IDENTICAL rate AND pitch.
        # Zero variation = one consistent speaker, no "two people" effect.
        # Rate +3% keeps it slightly brisk but natural.
        # Pitch -5Hz gives warm, professional male tone.
        fixed_rate = '+3%'
        fixed_pitch = '-5Hz'
        fixed_prosody = f'rate="{fixed_rate}" pitch="{fixed_pitch}"'
        emotion_map = {
            'excited':  (fixed_prosody, 'default'),
            'dramatic': (fixed_prosody, 'default'),
            'funny':    (fixed_prosody, 'default'),
            'sad':      (fixed_prosody, 'default'),
            'angry':    (fixed_prosody, 'default'),
            'scared':   (fixed_prosody, 'default'),
            'sarcastic':(fixed_prosody, 'default'),
            'calm':     (fixed_prosody, 'default'),
            'serious':  (fixed_prosody, 'default'),
            'cheerful': (fixed_prosody, 'default'),
            'whisper':  (fixed_prosody, 'default'),
            'neutral':  (fixed_prosody, 'default'),
            'default':  (fixed_prosody, 'default'),
        }

        prosody_attrs, style = emotion_map.get(emotion, emotion_map['neutral'])

        # Escape XML special characters in text
        safe_text = (text
                     .replace('&', '&amp;')
                     .replace('<', '&lt;')
                     .replace('>', '&gt;')
                     .replace('"', '&quot;'))

        ssml = f"""<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis"
       xmlns:mstts="http://www.w3.org/2001/mstts" xml:lang="tr-TR">
  <voice name="{self.voice_name}">
    <prosody {prosody_attrs}>
      {safe_text}
    </prosody>
  </voice>
</speak>"""
        return ssml

    def _synthesize_to_file(self, ssml: str, output_path: str):
        """Call Azure TTS REST API and save audio to WAV file."""
        headers = {
            'Ocp-Apim-Subscription-Key': self.api_key,
            'Content-Type': 'application/ssml+xml',
            'X-Microsoft-OutputFormat': 'riff-24khz-16bit-mono-pcm',
            'User-Agent': 'AegisProtocol-ViralEditor',
        }

        data = ssml.encode('utf-8')
        req = urllib.request.Request(self.endpoint, data=data, method='POST')
        for k, v in headers.items():
            req.add_header(k, v)

        try:
            resp = urllib.request.urlopen(req, timeout=30)
            audio_data = resp.read()
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Azure TTS failed ({e.code}): {error_body}")

        with open(output_path, 'wb') as f:
            f.write(audio_data)

    def _get_wav_duration(self, path: str) -> float:
        """Get WAV file duration in seconds."""
        try:
            import wave
            with wave.open(path, 'r') as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                return frames / rate
        except Exception:
            # Fallback: use file size estimation
            size = os.path.getsize(path)
            # riff-24khz-16bit-mono = 48000 bytes/sec + 44 byte header
            return max(0.1, (size - 44) / 48000)

    def _concat_wavs(self, wav_files: list, output_path: str, gap: float = 0.3):
        """Concatenate WAV files with silence gaps between them using FFmpeg."""
        if len(wav_files) == 1:
            import shutil
            shutil.copy2(wav_files[0], output_path)
            return

        # Create a concat list file for FFmpeg
        list_path = output_path + '.concat.txt'
        
        # Generate silence file
        silence_path = output_path + '.silence.wav'
        import subprocess
        subprocess.run([
            'ffmpeg', '-y', '-f', 'lavfi', '-i',
            f'anullsrc=r=24000:cl=mono:d={gap}',
            '-acodec', 'pcm_s16le', silence_path,
            '-loglevel', 'quiet'
        ], check=True)

        with open(list_path, 'w', encoding='utf-8') as f:
            for i, wav in enumerate(wav_files):
                safe = wav.replace('\\', '/').replace("'", "'\\''")
                f.write(f"file '{safe}'\n")
                if i < len(wav_files) - 1:
                    safe_sil = silence_path.replace('\\', '/').replace("'", "'\\''")
                    f.write(f"file '{safe_sil}'\n")

        subprocess.run([
            'ffmpeg', '-y', '-f', 'concat', '-safe', '0',
            '-i', list_path,
            '-acodec', 'pcm_s16le', '-ar', '24000', '-ac', '1',
            output_path, '-loglevel', 'quiet'
        ], check=True)

        # Cleanup
        try:
            os.remove(list_path)
            os.remove(silence_path)
        except OSError:
            pass

    def cleanup(self, output_dir: str):
        """Remove temp TTS files."""
        import shutil
        if os.path.exists(output_dir):
            shutil.rmtree(output_dir, ignore_errors=True)
