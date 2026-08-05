# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Viral Hook Algorithm

Analyzes transcript + audio energy to find the most engaging
3-5 second moment. Moves it to the video start as the "hook"
with a "Wait for it..." overlay.
"""

from dataclasses import dataclass
from typing import List, Tuple, Optional


@dataclass
class HookCandidate:
    """A potential hook segment"""
    start: float
    end: float
    score: float       # higher = more viral
    reason: str        # why it scored high
    text: str          # transcript in this range


# Keywords that indicate a viral moment (multi-language)
HOOK_KEYWORDS = {
    'en': {
        'high': ['crash', 'accident', 'help', 'unbelievable', 'watch',
                 'incredible', 'insane', 'crazy', 'amazing', 'no way',
                 'oh my god', 'what the', 'look at this', 'holy'],
        'medium': ['wow', 'whoa', 'damn', 'seriously', 'wait',
                   'check this', 'believe', 'never', 'first time'],
    },
    'tr': {
        'high': ['kaza', 'dikkat', 'yardım', 'inanamıyorum', 'bak',
                 'muhteşem', 'deli', 'çılgın', 'imkansız', 'olamaz',
                 'allah', 'aman', 'dur', 'hayır'],
        'medium': ['vay', 'hadi', 'ciddi', 'gerçekten', 'bekle',
                   'şuna bak', 'ilk defa', 'hiç', 'süper'],
    }
}


class HookFinder:
    """
    Finds the best "hook" moment to front-load the video.

    Scoring system:
      - Audio energy spikes: +30 points for top 10% peaks
      - Hook keywords: +50 (high) / +25 (medium)
      - Proximity to action (energy variance): +20
      - Speech density: +10 if words are rapid
    """

    def __init__(self, hook_duration: float = 4.0,
                 min_hook_position: float = 3.0):
        self.hook_duration = hook_duration
        self.min_hook_position = min_hook_position  # don't pick from first 3s

    def find_hook(self,
                  words: list,
                  energy_peaks: List[Tuple[float, float]],
                  duration: float,
                  language: str = 'en') -> Optional[HookCandidate]:
        """
        Scan video for best hook moment.

        Args:
            words: List of word dicts with 'text', 'start', 'end'
            energy_peaks: [(timestamp, normalized_amplitude)]
            duration: total video duration
            language: 'en' or 'tr'

        Returns:
            HookCandidate or None if no good hook found
        """
        print("  🎣 Searching for viral hook moment...")

        if duration < 15:
            print("  ⚠️  Video too short for hook reordering")
            return None

        # Generate candidate windows
        step = 0.5  # slide by 0.5s
        candidates = []
        t = self.min_hook_position

        while t + self.hook_duration <= duration - 2:
            score, reason, text = self._score_window(
                t, t + self.hook_duration,
                words, energy_peaks, language
            )
            candidates.append(HookCandidate(
                start=round(t, 2),
                end=round(t + self.hook_duration, 2),
                score=score,
                reason=reason,
                text=text
            ))
            t += step

        if not candidates:
            return None

        # Sort by score
        candidates.sort(key=lambda c: c.score, reverse=True)
        best = candidates[0]

        if best.score < 30:
            print("  ⚠️  No strong hook found (best score: {:.0f})".format(best.score))
            return None

        print(f"  ✓ Hook found at {best.start:.1f}s–{best.end:.1f}s "
              f"(score: {best.score:.0f}, reason: {best.reason})")
        print(f"    \"{best.text[:60]}...\"" if len(best.text) > 60 else f"    \"{best.text}\"")
        return best

    def _score_window(self, start: float, end: float,
                      words: list, energy_peaks: List[Tuple[float, float]],
                      language: str) -> Tuple[float, str, str]:
        """Score a time window for hook potential"""
        score = 0.0
        reasons = []

        # ── 1. Audio energy in window ──
        window_peaks = [amp for ts, amp in energy_peaks
                        if start <= ts <= end]
        if window_peaks:
            avg_energy = sum(window_peaks) / len(window_peaks)
            max_energy = max(window_peaks)

            if max_energy > 0.85:
                score += 35
                reasons.append("peak_energy")
            elif max_energy > 0.7:
                score += 20
                reasons.append("high_energy")

            # Energy variance (dynamic = more interesting)
            if len(window_peaks) > 2:
                import numpy as np
                variance = float(np.var(window_peaks))
                if variance > 0.05:
                    score += 15
                    reasons.append("dynamic")

        # ── 2. Keyword matching ──
        window_words = [w for w in words
                        if hasattr(w, 'start') and start <= w.start <= end]
        if not window_words:
            # Try dict format
            window_words = [w for w in words
                           if isinstance(w, dict) and start <= w.get('start', 0) <= end]

        window_text = ' '.join(
            (w.text if hasattr(w, 'text') else w.get('text', ''))
            for w in window_words
        ).lower()

        kw_set = HOOK_KEYWORDS.get(language, HOOK_KEYWORDS['en'])
        for kw in kw_set.get('high', []):
            if kw in window_text:
                score += 50
                reasons.append(f"keyword:{kw}")
                break

        for kw in kw_set.get('medium', []):
            if kw in window_text:
                score += 25
                reasons.append(f"keyword:{kw}")
                break

        # ── 3. Speech density ──
        if len(window_words) > 0:
            words_per_sec = len(window_words) / (end - start)
            if words_per_sec > 3:
                score += 10
                reasons.append("fast_speech")

        reason = '+'.join(reasons) if reasons else 'none'
        return score, reason, window_text

    def generate_hook_structure(self, hook: HookCandidate,
                                 duration: float) -> List[Tuple[float, float]]:
        """
        Generate segment ordering for hooked video:
          1. Hook segment (3-5s)
          2. Brief flash/overlay ("Wait for it...")
          3. Original video from start (skipping hook segment to avoid repeat)

        Returns list of (start, end) source time ranges in playback order.
        """
        segments = [
            # 1. The hook
            (hook.start, hook.end),
            # 2. First part (before hook)
            (0.0, hook.start),
            # 3. Rest (after hook)
            (hook.end, duration),
        ]

        # Filter empty segments
        segments = [(s, e) for s, e in segments if e - s > 0.1]
        return segments
