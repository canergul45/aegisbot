# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Subtitle Engine — The "Viral Captioner"

Handles:
  - Whisper transcription with word-level timestamps
  - .ASS subtitle generation with advanced styling
  - Speaker color coding
  - Sentiment-aware emoji injection
  - Karaoke / word-pop animation effects
"""

import subprocess
import os
import re
import json
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from datetime import timedelta


@dataclass
class Word:
    """A single word with timestamp"""
    text: str
    start: float
    end: float
    probability: float = 0.9
    speaker: str = 'A'


@dataclass
class CaptionLine:
    """A line of caption (group of words)"""
    words: List[Word]
    text: str
    start: float
    end: float
    speaker: str = 'A'
    sentiment: str = 'neutral'
    emoji: str = ''


class SubtitleEngine:
    """
    Advanced .ASS subtitle generator.

    Features:
      - Word-level timestamps from Whisper
      - Speaker-differentiated colors
      - Sentiment emoji injection
      - TikTok-safe center-bottom positioning
      - Karaoke word-highlight effect
    """

    # Speaker colors (ASS BGR format: &HBBGGRR&)
    SPEAKER_COLORS = {
        'A': '&H00FFFF&',     # Cyan (main speaker)
        'B': '&H00FFFF&',     # Yellow
        'C': '&H0080FF&',     # Orange
        'default': '&HFFFFFF&'  # White
    }

    # Sentiment → emoji mapping
    SENTIMENT_EMOJIS = {
        'gratitude': '🙏',
        'joy': '😊',
        'excitement': '🔥',
        'anger': '😤',
        'sadness': '😢',
        'fear': '😨',
        'danger': '⚠️',
        'surprise': '😱',
        'love': '❤️',
        'humor': '😂',
        'neutral': '',
    }

    # Keywords that trigger sentiment (simple rule-based fallback)
    SENTIMENT_KEYWORDS = {
        'danger': ['crash', 'accident', 'careful', 'watch out', 'danger', 'help', 'stop', 'brake', 'fall'],
        'gratitude': ['thank', 'thanks', 'appreciate', 'grateful', 'bless', 'teşekkür', 'sağol'],
        'excitement': ['awesome', 'amazing', 'incredible', 'unbelievable', 'wow', 'harika', 'muhteşem'],
        'joy': ['happy', 'great', 'love it', 'perfect', 'nice', 'good', 'güzel', 'süper'],
        'fear': ['scared', 'afraid', 'horror', 'terrify', 'korku'],
        'anger': ['angry', 'hate', 'stupid', 'idiot', 'damn', 'kızgın'],
        'humor': ['funny', 'lol', 'haha', 'joke', 'komik'],
        'surprise': ['what', 'no way', 'really', 'seriously', 'gerçekten'],
    }

    def __init__(self, model_size: str = 'base',
                 primary_color: str = '&H00FFFFFF&',
                 highlight_color: str = '&H0000FFFF&',
                 font_name: str = 'Arial Black',
                 font_size: int = 80):
        self.model_size = model_size
        self.whisper_model = None
        self.font_name = font_name
        self.font_size = font_size
        self.primary_color = primary_color
        self.highlight_color = highlight_color

        self.words: List[Word] = []
        self.caption_lines: List[CaptionLine] = []

    def _load_model(self):
        if self.whisper_model is None:
            print(f"  🎙️ Loading Whisper ({self.model_size})...")
            import whisper  # Lazy import to avoid slow torch load
            self.whisper_model = whisper.load_model(self.model_size)

    # ─── TRANSCRIBE ───────────────────────────────────────────────
    def transcribe(self, video_path: str, language: str = None) -> List[Word]:
        """
        Transcribe video and extract word-level timestamps.
        """
        self._load_model()
        print("  📝 Transcribing audio...")

        # Extract audio for whisper
        audio_path = video_path.rsplit('.', 1)[0] + '_whisper_tmp.wav'
        subprocess.run([
            'ffmpeg', '-i', video_path,
            '-vn', '-acodec', 'pcm_s16le',
            '-ar', '16000', '-ac', '1',
            audio_path, '-y', '-loglevel', 'quiet'
        ], check=True)

        result = self.whisper_model.transcribe(
            audio_path,
            word_timestamps=True,
            language=language,
            fp16=False,
            task='transcribe'
        )

        self.words = []
        for seg in result.get('segments', []):
            for w in seg.get('words', []):
                self.words.append(Word(
                    text=w['word'].strip(),
                    start=w['start'],
                    end=w['end'],
                    probability=w.get('probability', 0.9)
                ))

        # Cleanup
        if os.path.exists(audio_path):
            os.remove(audio_path)

        detected_lang = result.get('language', 'unknown')
        print(f"  ✓ Transcribed {len(self.words)} words (lang: {detected_lang})")
        return self.words

    # ─── GROUP INTO LINES ─────────────────────────────────────────
    def group_into_lines(self, max_words: int = 5,
                          max_duration: float = 3.0) -> List[CaptionLine]:
        """
        Group words into display lines.
        Rules:
          - Max 5 words per line
          - Max 3s per line
          - Break on long pauses (>0.4s)
        """
        if not self.words:
            return []

        self.caption_lines = []
        current_words = []

        for word in self.words:
            # Check if we should start a new line
            should_break = False

            if len(current_words) >= max_words:
                should_break = True
            elif current_words and (word.start - current_words[-1].end) > 0.4:
                should_break = True
            elif current_words and (word.end - current_words[0].start) > max_duration:
                should_break = True

            if should_break and current_words:
                self._flush_line(current_words)
                current_words = []

            current_words.append(word)

        if current_words:
            self._flush_line(current_words)

        # Detect sentiment for each line
        self._detect_sentiments()

        print(f"  ✓ Grouped into {len(self.caption_lines)} caption lines")
        return self.caption_lines

    def _flush_line(self, words: List[Word]):
        """Create a CaptionLine from word list"""
        text = ' '.join(w.text for w in words)
        self.caption_lines.append(CaptionLine(
            words=list(words),
            text=text,
            start=words[0].start,
            end=words[-1].end,
            speaker=words[0].speaker
        ))

    # ─── SENTIMENT DETECTION ─────────────────────────────────────
    def _detect_sentiments(self):
        """Rule-based sentiment + emoji for each caption line"""
        for line in self.caption_lines:
            text_lower = line.text.lower()
            detected = 'neutral'

            for sentiment, keywords in self.SENTIMENT_KEYWORDS.items():
                for kw in keywords:
                    if kw in text_lower:
                        detected = sentiment
                        break
                if detected != 'neutral':
                    break

            line.sentiment = detected
            line.emoji = self.SENTIMENT_EMOJIS.get(detected, '')

    # ─── GENERATE .ASS FILE ──────────────────────────────────────
    def generate_ass(self, output_path: str,
                      video_width: int = 1080,
                      video_height: int = 1920,
                      use_karaoke: bool = True) -> str:
        """
        Generate a professional .ASS subtitle file.

        Features:
          - Karaoke word-by-word highlight
          - Speaker color coding
          - Sentiment emoji
          - TikTok-safe positioning (MarginV=180)
        """
        print("  🎨 Generating .ASS subtitles...")

        # ASS Header
        header = self._ass_header(video_width, video_height)

        # Events
        events = "[Events]\n"
        events += "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"

        for line in self.caption_lines:
            start_ts = self._format_ass_time(line.start)
            end_ts = self._format_ass_time(line.end)

            if use_karaoke and len(line.words) > 1:
                # ── Per-word Active Highlighting with Pop-In Bounce ──
                # Current spoken word = Yellow (#FFFF00), rest = White
                # Each word bounces (scale up → down) when it becomes active
                for idx, word in enumerate(line.words):
                    w_start = self._format_ass_time(word.start)
                    if idx < len(line.words) - 1:
                        w_end = self._format_ass_time(line.words[idx + 1].start)
                    else:
                        w_end = end_ts

                    # Build full line text with active word highlighted
                    text_parts = []
                    for j, w in enumerate(line.words):
                        if j == idx:
                            # Active word: Yellow (no bounce)
                            text_parts.append(
                                "{\\1c&H0000FFFF&}" + w.text
                            )
                        else:
                            # Inactive: White
                            text_parts.append(
                                "{\\1c&H00FFFFFF&}" + w.text
                            )
                    line_text = ' '.join(text_parts)
                    # Append emoji on last word event
                    if idx == len(line.words) - 1 and line.emoji:
                        line_text += f" {line.emoji}"

                    events += (
                        f"Dialogue: 0,{w_start},{w_end},"
                        f"Default,,0,0,180,,"
                        f"{line_text}\n"
                    )
            else:
                text = line.text
                if line.emoji:
                    text = f"{text} {line.emoji}"
                events += (
                    f"Dialogue: 0,{start_ts},{end_ts},"
                    f"Default,,0,0,180,,"
                    f"{{\\fad(100,100)}}{text}\n"
                )

        ass_content = header + "\n" + events

        with open(output_path, 'w', encoding='utf-8-sig') as f:
            f.write(ass_content)

        print(f"  ✓ ASS subtitles → {os.path.basename(output_path)}")
        return output_path

    def _build_karaoke_text(self, line: CaptionLine) -> str:
        """
        Build ASS karaoke text where each word highlights when spoken.
        Uses \\kf (smooth fill) for word-level karaoke — no bounce.
        """
        parts = []
        for i, word in enumerate(line.words):
            duration_cs = int((word.end - word.start) * 100)
            duration_cs = max(duration_cs, 10)
            parts.append(
                f"{{\\kf{duration_cs}}}{word.text}"
            )
        return ' '.join(parts)

    def _ass_header(self, width: int, height: int) -> str:
        """Generate premium ASS file header with professional styles"""
        # Premium styling: Bold white text with strong black outline,
        # subtle shadow, neon glow highlight effect
        return f"""[Script Info]
Title: ViralAutoEditor Premium Subtitles
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial Black,{self.font_size},&H00FFFFFF&,&H00FFFFFF&,&H00000000&,&H00000000&,-1,0,0,0,100,100,2.5,0,1,6,3,2,60,60,220,1
Style: Highlight,Arial Black,{int(self.font_size * 1.1)},&H0000FFFF&,&H00FFFFFF&,&H00000000&,&H00000000&,-1,0,0,0,105,105,2.5,0,1,6,3,2,60,60,220,1
Style: NarrationMain,Arial Black,{self.font_size},&H00FFFFFF&,&H00FFFFFF&,&H00000000&,&H00000000&,-1,0,0,0,100,100,2.0,0,1,6,3,2,50,50,200,1
Style: NarrationGlow,Arial Black,{self.font_size},&H00FFFFFF&,&H00FFFFFF&,&H00000000&,&H00000000&,-1,0,0,0,100,100,2.0,0,1,6,3,2,50,50,200,1
"""

    @staticmethod
    def _format_ass_time(seconds: float) -> str:
        """Convert seconds to ASS time format (H:MM:SS.cs)"""
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        cs = int((seconds % 1) * 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    # ─── NARRATION SUBTITLES ─────────────────────────────────────
    def generate_narration_ass(self, narration_result,
                                output_path: str,
                                video_width: int = 1080,
                                video_height: int = 1920) -> str:
        """
        Generate premium .ASS subtitles from Azure TTS narration result.
        Uses word-level timestamps from TTS for karaoke effect.
        Two-layer rendering: glow background + sharp foreground.
        
        Args:
            narration_result: NarrationResult from AzureTTS (has .words and .lines)
            output_path: Where to write the .ASS file
        """
        print("  🎨 Generating premium narration subtitles...")

        header = self._ass_header(video_width, video_height)

        events = "[Events]\n"
        events += "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"

        # Determine narration end boundary — no subtitles past this point
        narration_end = narration_result.duration if narration_result.duration else 999999

        # ── HELPER: Split long lines (max 25 chars or 5 words) ──
        def _split_if_long(text: str, start: float, end: float):
            """Split text if too long for screen. Returns list of (text, start, end)."""
            MAX_CHARS = 25
            MAX_WORDS = 5
            
            words = text.split()
            if len(text) <= MAX_CHARS and len(words) <= MAX_WORDS:
                return [(text, start, end)]
            
            # Split into halves
            mid = len(words) // 2
            if mid < 1:
                return [(text, start, end)]
            
            text_a = ' '.join(words[:mid])
            text_b = ' '.join(words[mid:])
            mid_time = start + (end - start) * (mid / len(words))
            
            # Recursively split if still too long
            result = []
            result.extend(_split_if_long(text_a, start, mid_time))
            result.extend(_split_if_long(text_b, mid_time, end))
            return result

        for line_info in narration_result.lines:
            # Skip lines that start at or past the narration end (overflow guard)
            if line_info['start'] >= narration_end:
                continue

            # Split long lines to fit screen (max 25 chars / 5 words)
            segments = _split_if_long(
                line_info['text'],
                line_info['start'],
                min(line_info['end'], narration_end)
            )

            for seg_text, seg_start, seg_end in segments:
                start_ts = self._format_ass_time(seg_start)
                end_ts = self._format_ass_time(seg_end)

                # Find words that fall within this segment's time range
                line_words = [
                    w for w in narration_result.words
                    if w.start >= seg_start - 0.05 and w.end <= seg_end + 0.05
                    and w.start < narration_end
                ]

                # Clean text for display — now matches TTS-sanitized text exactly
                # (what's spoken = what's shown on screen)
                display_text = seg_text

                # Since subtitle text now comes from TTS-sanitized output,
                # use SpokenWord.text directly for karaoke — guaranteed match.
                display_words = [w.text for w in line_words] if line_words else display_text.split()

                # Layer 0: Glow background — KALDIRILDI (mavi blur artefact yapıyordu)

                if line_words and len(line_words) > 1:
                    # Match original display words to TTS word timestamps.
                    # When word counts match → 1:1 mapping (use original word
                    # text with TTS timing). When they differ (e.g. "100" →
                    # "yüz" is 1:1 but "1500" → "bin beş yüz" is 1:3) → fall
                    # back to showing the full display line without karaoke.
                    if len(display_words) == len(line_words):
                        # ── Per-word Active Highlighting (original text) ──
                        for idx, w in enumerate(line_words):
                            w_start_ts = self._format_ass_time(w.start)
                            if idx < len(line_words) - 1:
                                w_end_ts = self._format_ass_time(line_words[idx + 1].start)
                            else:
                                w_end_ts = end_ts

                            text_parts = []
                            for j in range(len(display_words)):
                                if j == idx:
                                    text_parts.append(
                                        "{\\1c&H0000FFFF&}" + display_words[j]
                                    )
                                else:
                                    text_parts.append(
                                        "{\\1c&H00FFFFFF&}" + display_words[j]
                                    )

                            events += (
                                f"Dialogue: 1,{w_start_ts},{w_end_ts},"
                                f"NarrationMain,,0,0,200,,"
                                f"{' '.join(text_parts)}\n"
                            )
                    else:
                        # Word count mismatch — show full display line with fade
                        events += (
                            f"Dialogue: 1,{start_ts},{end_ts},"
                            f"NarrationMain,,0,0,200,,"
                            f"{{\\fad(150,150)}}{display_text}\n"
                        )
                else:
                    # Single word or no words — clean display
                    events += (
                        f"Dialogue: 1,{start_ts},{end_ts},"
                        f"NarrationMain,,0,0,200,,"
                        f"{{\\fad(150,150)}}{display_text}\n"
                    )

        ass_content = header + "\n" + events

        with open(output_path, 'w', encoding='utf-8-sig') as f:
            f.write(ass_content)

        line_count = len(narration_result.lines)
        print(f"  ✓ Premium narration subtitles → {os.path.basename(output_path)} ({line_count} lines)")
        return output_path
