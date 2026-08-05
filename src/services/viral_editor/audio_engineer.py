# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Audio Engineering — The "Sound Mixer"

Handles:
  - Voice Activity Detection (VAD) for silence removal
  - Audio energy peaks for dynamic zoom
  - Background music auto-ducking via sidechain
  - Loudness normalization to -14 LUFS
  - EQ presets for voice enhancement
  - AI-recommended audio mix levels
"""

import subprocess
import json
import numpy as np
import os
import struct
import wave
from dataclasses import dataclass
from typing import List, Tuple, Optional


# ═══════════════════════════════════════════════════════════════════
#  EQ PRESETS (FFmpeg equalizer chains)
# ═══════════════════════════════════════════════════════════════════

EQ_PRESETS = {
    'voice_clarity': (
        # Cut mud (200-400Hz), boost presence (2-4kHz), air (10kHz)
        "equalizer=f=300:t=q:w=1.5:g=-3,"
        "equalizer=f=3000:t=q:w=1.2:g=4,"
        "equalizer=f=10000:t=q:w=2.0:g=2,"
        "highpass=f=80"
    ),
    'warm_broadcast': (
        # Warm low-mids, smooth highs — broadcast/podcast feel
        "equalizer=f=150:t=q:w=1.0:g=2,"
        "equalizer=f=800:t=q:w=1.5:g=1,"
        "equalizer=f=5000:t=q:w=2.0:g=-1,"
        "equalizer=f=12000:t=q:w=2.0:g=-2,"
        "highpass=f=60"
    ),
    'crisp_podcast': (
        # Tight low end, strong presence, crisp highs
        "highpass=f=100,"
        "equalizer=f=250:t=q:w=1.0:g=-2,"
        "equalizer=f=2500:t=q:w=1.0:g=3,"
        "equalizer=f=6000:t=q:w=1.5:g=2,"
        "equalizer=f=12000:t=q:w=2.0:g=1"
    ),
}


def get_eq_filter(preset_name: str) -> str:
    """Get FFmpeg EQ filter chain for a named preset."""
    return EQ_PRESETS.get(preset_name, EQ_PRESETS['voice_clarity'])


# ═══════════════════════════════════════════════════════════════════
#  GOLDEN RATIO AUDIO MIX LEVELS
# ═══════════════════════════════════════════════════════════════════

# Default mix levels in dB (can be overridden by AI recommendation)
GOLDEN_MIX_LEVELS = {
    'narration_db': -6.0,
    'original_audio_db': -18.0,
    'music_db': -22.0,
    'sfx_db': -14.0,
}


def db_to_volume(db: float) -> float:
    """Convert dB to FFmpeg volume multiplier."""
    return 10.0 ** (db / 20.0)


@dataclass
class SpeechSegment:
    """A speech segment detected by VAD"""
    start: float    # seconds
    end: float      # seconds
    is_speech: bool = True


@dataclass
class AudioProfile:
    """Complete audio analysis result"""
    speech_segments: List[SpeechSegment]
    silence_segments: List[SpeechSegment]
    energy_peaks: List[Tuple[float, float]]    # (time, amplitude 0..1)
    duration: float
    sample_rate: int
    has_speech: bool
    speech_ratio: float     # 0..1 how much of the video has speech


class AudioEngineer:
    """
    Analyzes audio for:
      1. Voice Activity Detection → jump cut map
      2. Energy peaks → dynamic zoom triggers
      3. Generates FFmpeg audio filter chains
    """

    def __init__(self, source_path: str):
        self.source_path = source_path
        self.audio_path = None
        self.profile: Optional[AudioProfile] = None

    # ─── EXTRACT AUDIO ────────────────────────────────────────────
    def extract_audio(self) -> str:
        """Extract audio as 16kHz mono WAV for analysis"""
        self.audio_path = self.source_path.rsplit('.', 1)[0] + '_audio_tmp.wav'
        subprocess.run([
            'ffmpeg', '-i', self.source_path,
            '-vn', '-acodec', 'pcm_s16le',
            '-ar', '16000', '-ac', '1',
            self.audio_path, '-y', '-loglevel', 'quiet'
        ], check=True)
        print(f"  🔊 Audio extracted → {os.path.basename(self.audio_path)}")
        return self.audio_path

    # ─── VAD (Energy-Based) ───────────────────────────────────────
    def analyze(self, min_silence_dur: float = 0.5,
                energy_percentile: float = 25,
                peak_sample_interval: float = 0.25) -> AudioProfile:
        """
        Full audio analysis:
          1. Energy-based VAD (no ML dependency)
          2. Energy peak detection for zoom
        """
        print("  🎤 Analyzing audio...")

        if not self.audio_path:
            self.extract_audio()

        # Read WAV
        samples, sr = self._read_wav(self.audio_path)
        duration = len(samples) / sr

        # ── VAD: Energy-based ──
        frame_size = int(0.03 * sr)     # 30ms frames
        hop_size = int(0.01 * sr)       # 10ms hop
        n_frames = (len(samples) - frame_size) // hop_size + 1

        energies = np.zeros(n_frames)
        for i in range(n_frames):
            start = i * hop_size
            frame = samples[start:start + frame_size].astype(np.float64)
            energies[i] = np.sqrt(np.mean(frame ** 2))

        # Threshold: percentile-based
        threshold = np.percentile(energies[energies > 0], energy_percentile) if np.any(energies > 0) else 0.001

        # Classify frames
        is_speech = energies > threshold
        frame_times = np.arange(n_frames) * (hop_size / sr)

        # Convert frames → segments
        speech_segments = []
        silence_segments = []
        in_speech = False
        seg_start = 0.0

        for i in range(n_frames):
            t = frame_times[i]
            if is_speech[i] and not in_speech:
                # Speech starts
                if i > 0:
                    silence_dur = t - seg_start
                    if silence_dur >= min_silence_dur:
                        silence_segments.append(SpeechSegment(seg_start, t, False))
                in_speech = True
                seg_start = t
            elif not is_speech[i] and in_speech:
                # Speech ends
                speech_segments.append(SpeechSegment(seg_start, t, True))
                in_speech = False
                seg_start = t

        # Close last segment
        if in_speech:
            speech_segments.append(SpeechSegment(seg_start, duration, True))
        else:
            silence_dur = duration - seg_start
            if silence_dur >= min_silence_dur:
                silence_segments.append(SpeechSegment(seg_start, duration, False))

        # Merge short speech gaps (< min_silence_dur)
        speech_segments = self._merge_close_segments(speech_segments, min_silence_dur)

        # ── Energy peaks for zoom ──
        energy_peaks = self._compute_energy_peaks(
            samples, sr, peak_sample_interval
        )

        # ── Profile ──
        total_speech = sum(s.end - s.start for s in speech_segments)
        speech_ratio = total_speech / duration if duration > 0 else 0

        self.profile = AudioProfile(
            speech_segments=speech_segments,
            silence_segments=silence_segments,
            energy_peaks=energy_peaks,
            duration=duration,
            sample_rate=sr,
            has_speech=len(speech_segments) > 0,
            speech_ratio=round(speech_ratio, 3)
        )

        print(f"  ✓ Speech: {len(speech_segments)} segments ({speech_ratio:.0%} of video)")
        print(f"  ✓ Silences: {len(silence_segments)} removable gaps")
        print(f"  ✓ Energy peaks: {len([p for p in energy_peaks if p[1] > 0.75])} high-intensity moments")

        return self.profile

    def _merge_close_segments(self, segments: List[SpeechSegment],
                               min_gap: float) -> List[SpeechSegment]:
        """Merge speech segments separated by gaps < min_gap"""
        if not segments:
            return segments

        merged = [segments[0]]
        for seg in segments[1:]:
            if seg.start - merged[-1].end < min_gap:
                merged[-1].end = seg.end
            else:
                merged.append(seg)
        return merged

    def _compute_energy_peaks(self, samples: np.ndarray, sr: int,
                               interval: float) -> List[Tuple[float, float]]:
        """Compute normalized energy at regular intervals"""
        window = int(interval * sr)
        peaks = []
        max_energy = 0.001

        # First pass: find max
        for i in range(0, len(samples) - window, window):
            chunk = samples[i:i + window].astype(np.float64)
            energy = np.sqrt(np.mean(chunk ** 2))
            max_energy = max(max_energy, energy)

        # Second pass: normalize
        for i in range(0, len(samples) - window, window):
            t = i / sr
            chunk = samples[i:i + window].astype(np.float64)
            energy = np.sqrt(np.mean(chunk ** 2))
            normalized = min(1.0, energy / max_energy)
            peaks.append((round(t, 3), round(normalized, 3)))

        return peaks

    def _read_wav(self, path: str) -> Tuple[np.ndarray, int]:
        """Read WAV file into numpy array"""
        with wave.open(path, 'rb') as wf:
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
            samples = np.frombuffer(raw, dtype=np.int16)
        return samples, sr

    # ─── JUMP CUT MAP ────────────────────────────────────────────
    def get_keep_segments(self, padding: float = 0.08) -> List[Tuple[float, float]]:
        """
        Returns list of (start, end) to KEEP (inverse of silences).
        Adds padding to preserve natural speech onset.
        """
        if not self.profile:
            self.analyze()

        keeps = []
        for seg in self.profile.speech_segments:
            start = max(0, seg.start - padding)
            end = min(self.profile.duration, seg.end + padding)
            keeps.append((round(start, 3), round(end, 3)))

        # Merge overlapping
        if not keeps:
            return [(0, self.profile.duration)]

        merged = [keeps[0]]
        for s, e in keeps[1:]:
            if s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))

        return merged

    # ─── FFMPEG AUDIO FILTERS ─────────────────────────────────────
    def build_audio_filter(self, music_path: Optional[str] = None,
                            music_volume: float = 0.15,
                            normalize_lufs: float = -14.0) -> dict:
        """
        Build FFmpeg audio filter configuration.

        Returns dict with:
          - 'inputs': list of input files needed
          - 'filter_complex': the audio filter chain string
          - 'output_mapping': which stream label to use for output
        """
        filters = {}

        if music_path and os.path.exists(music_path):
            # Sidechain compression: music ducks under speech
            # CRITICAL: asplit duplicates audio stream so it can be used as
            # both sidechain control AND mix input (FFmpeg pads are single-use)
            filters['inputs'] = [music_path]
            filters['filter_complex'] = (
                # Split audio: one copy for sidechain control, one for final mix
                f"[0:a]asplit=2[a_sc][a_mix];"
                # Pad/trim music to video length
                f"[1:a]aloop=loop=-1:size=2e+09,atrim=duration={self.profile.duration},"
                f"volume={music_volume}[music];"
                # Sidechain: speech controls music volume (-15dB ducking)
                f"[music][a_sc]sidechaincompress="
                f"threshold=0.015:ratio=15:attack=10:release=250:"
                f"knee=2:level_in=1:level_sc=1[ducked];"
                # Mix speech + ducked music
                f"[a_mix][ducked]amix=inputs=2:duration=first:dropout_transition=2,"
                # Loudness normalization
                f"loudnorm=I={normalize_lufs}:TP=-1.5:LRA=11[aout]"
            )
            filters['output_mapping'] = '[aout]'
        else:
            # No music — just normalize
            filters['inputs'] = []
            filters['filter_complex'] = (
                f"[0:a]loudnorm=I={normalize_lufs}:TP=-1.5:LRA=11[aout]"
            )
            filters['output_mapping'] = '[aout]'

        return filters

    # ─── CLEANUP ──────────────────────────────────────────────────
    def cleanup(self):
        """Remove temporary audio files"""
        if self.audio_path and os.path.exists(self.audio_path):
            os.remove(self.audio_path)
            self.audio_path = None
