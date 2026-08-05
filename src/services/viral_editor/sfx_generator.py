# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
SFX Generator — Sound Effect Engine

Generates synthetic sound effects for viral video editing:
  - Whoosh (transitions / fast moments)
  - Pop (text appearance)
  - Ding (highlights / important moments)
  - Bass drop (hook / high energy)
  - Rise (tension building)

All SFX are generated programmatically with NumPy — no external files needed.
Outputs a pre-mixed WAV track aligned to video events.
"""

import os
import numpy as np
import struct
import wave
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class SfxEvent:
    """A single SFX event"""
    sfx_type: str       # 'whoosh' | 'pop' | 'ding' | 'bass_drop' | 'rise'
    timestamp: float     # When to play (seconds)
    volume: float = 0.3  # 0.0 - 1.0


class SfxGenerator:
    """
    Generates synthetic audio SFX and mixes them into a single WAV track.
    
    Usage:
        gen = SfxGenerator()
        events = gen.generate_from_captions(caption_lines, energy_peaks)
        sfx_path = gen.render_sfx_track(events, duration=60.0)
    """
    
    SAMPLE_RATE = 44100
    
    def __init__(self, output_dir: str = 'temp/sfx'):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
    
    # ─── SFX SYNTHESIS ────────────────────────────────────────────
    
    def _generate_whoosh(self, duration: float = 0.4, volume: float = 0.3) -> np.ndarray:
        """Quick whoosh/swipe sound — filtered noise with pitch sweep"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)
        
        # White noise
        noise = np.random.randn(n)
        
        # Envelope: quick attack, fast decay
        env = np.exp(-t * 8) * (1 - np.exp(-t * 50))
        
        # Low-pass simulation via running average
        kernel_size = 15
        kernel = np.ones(kernel_size) / kernel_size
        filtered = np.convolve(noise, kernel, mode='same')
        
        # Add slight pitch sweep
        freq_sweep = np.sin(2 * np.pi * (200 + 800 * t / duration) * t)
        
        result = (filtered * 0.6 + freq_sweep * 0.4) * env * volume
        return np.clip(result, -1, 1).astype(np.float32)
    
    def _generate_pop(self, duration: float = 0.15, volume: float = 0.35) -> np.ndarray:
        """Short pop/click sound — sine burst"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)
        
        # Quick sine burst at ~800Hz with sharp attack-decay
        freq = 800
        env = np.exp(-t * 30) * (1 - np.exp(-t * 200))
        
        signal = np.sin(2 * np.pi * freq * t) * env
        
        # Add a click transient
        click = np.zeros(n)
        if n > 50:
            click[:50] = np.exp(-np.linspace(0, 10, 50)) * 0.5
        
        result = (signal * 0.7 + click * 0.3) * volume
        return np.clip(result, -1, 1).astype(np.float32)
    
    def _generate_ding(self, duration: float = 0.5, volume: float = 0.25) -> np.ndarray:
        """Bell/ding/notification sound — decaying harmonics"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)
        
        # Fundamental + harmonics
        f0 = 1200  # High bell tone
        signal = (
            np.sin(2 * np.pi * f0 * t) * 1.0 +
            np.sin(2 * np.pi * f0 * 2 * t) * 0.5 +
            np.sin(2 * np.pi * f0 * 3 * t) * 0.25 +
            np.sin(2 * np.pi * f0 * 4.5 * t) * 0.1
        )
        
        # Envelope: instant attack, slow decay 
        env = np.exp(-t * 5)
        
        result = signal * env * volume / 2.0
        return np.clip(result, -1, 1).astype(np.float32)
    
    def _generate_bass_drop(self, duration: float = 0.6, volume: float = 0.4) -> np.ndarray:
        """Low bass impact — frequency drops from 150Hz to 40Hz"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)
        
        # Frequency sweep: high to low
        freq = 150 - 110 * (t / duration)
        phase = 2 * np.pi * np.cumsum(freq) / sr
        
        signal = np.sin(phase)
        
        # Punchy envelope
        env = np.exp(-t * 4) * (1 - np.exp(-t * 80))
        
        # Add sub-bass rumble
        sub = np.sin(2 * np.pi * 35 * t) * np.exp(-t * 3) * 0.3
        
        result = (signal * 0.7 + sub) * env * volume
        return np.clip(result, -1, 1).astype(np.float32)
    
    def _generate_rise(self, duration: float = 1.0, volume: float = 0.2) -> np.ndarray:
        """Rising tension sound — noise with increasing filtered frequency"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)
        
        # White noise with increasing envelope
        noise = np.random.randn(n) * 0.3
        
        # Rising sine
        freq = 200 + 2000 * (t / duration) ** 2
        phase = 2 * np.pi * np.cumsum(freq) / sr
        sine = np.sin(phase) * 0.7
        
        # Envelope: gradual rise
        env = (t / duration) ** 2
        
        result = (noise + sine) * env * volume
        return np.clip(result, -1, 1).astype(np.float32)

    def _generate_vinyl_scratch(self, duration: float = 0.35, volume: float = 0.3) -> np.ndarray:
        """Vinyl record scratch sound — reversed noise with frequency sweep"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)

        # Noise burst with bandpass character
        noise = np.random.randn(n)
        kernel = np.ones(8) / 8
        filtered = np.convolve(noise, kernel, mode='same')

        # Reverse sweep envelope (scratch feel)
        env = np.exp(-np.abs(t - duration * 0.3) * 12) * (1 - np.exp(-t * 100))

        # Add frequency sweep for "record" character
        freq_sweep = np.sin(2 * np.pi * (500 - 300 * t / duration) * t) * 0.3

        result = (filtered * 0.7 + freq_sweep) * env * volume
        return np.clip(result, -1, 1).astype(np.float32)

    def _generate_notification(self, duration: float = 0.4, volume: float = 0.25) -> np.ndarray:
        """Phone/app notification chime — two ascending tones"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)

        # Two-tone chime (like iOS notification)
        f1, f2 = 880, 1320
        half = n // 2

        tone1 = np.sin(2 * np.pi * f1 * t[:half])
        tone2 = np.sin(2 * np.pi * f2 * t[:half])

        # Quick attack-decay for each tone
        env1 = np.exp(-t[:half] * 8) * (1 - np.exp(-t[:half] * 200))
        env2 = np.exp(-t[:half] * 8) * (1 - np.exp(-t[:half] * 200))

        signal = np.zeros(n)
        signal[:half] = tone1 * env1
        signal[half:half + len(tone2)] += tone2 * env2

        # Add harmonics for richness
        harmonics = np.sin(2 * np.pi * f2 * 2 * t) * np.exp(-t * 12) * 0.15

        result = (signal + harmonics) * volume
        return np.clip(result, -1, 1).astype(np.float32)

    def _generate_heartbeat(self, duration: float = 0.8, volume: float = 0.35) -> np.ndarray:
        """Heartbeat thump — double low-frequency pulse"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)

        # Two pulses: lub-dub pattern
        pulse1_center = duration * 0.2
        pulse2_center = duration * 0.45
        pulse_width = 0.08

        env1 = np.exp(-((t - pulse1_center) / pulse_width) ** 2) * 1.0
        env2 = np.exp(-((t - pulse2_center) / pulse_width) ** 2) * 0.7

        # Low frequency sine (40-60Hz range)
        signal = np.sin(2 * np.pi * 45 * t) * (env1 + env2)

        # Add transient click
        click1 = np.exp(-((t - pulse1_center + 0.01) / 0.005) ** 2) * 0.4
        click2 = np.exp(-((t - pulse2_center + 0.01) / 0.005) ** 2) * 0.3

        result = (signal + click1 + click2) * volume
        return np.clip(result, -1, 1).astype(np.float32)

    def _generate_crowd_gasp(self, duration: float = 0.6, volume: float = 0.3) -> np.ndarray:
        """Crowd gasp/reaction — shaped noise with resonance"""
        sr = self.SAMPLE_RATE
        n = int(sr * duration)
        t = np.linspace(0, duration, n)

        # Noise base (crowd-like)
        noise = np.random.randn(n)

        # Bandpass filtering via cascaded moving averages (voice range: 300-3000Hz)
        kernel_lp = np.ones(15) / 15  # Low-pass
        kernel_hp = np.ones(3) / 3    # Mild high-pass
        filtered = np.convolve(noise, kernel_lp, mode='same')
        filtered = filtered - np.convolve(filtered, kernel_hp, mode='same') * 0.3

        # Envelope: sudden onset, medium decay (gasp shape)
        env = np.exp(-t * 3) * (1 - np.exp(-t * 40))

        # Add some formant-like resonances
        formant1 = np.sin(2 * np.pi * 500 * t) * np.exp(-t * 6) * 0.15
        formant2 = np.sin(2 * np.pi * 1200 * t) * np.exp(-t * 8) * 0.1

        result = (filtered * 0.7 + formant1 + formant2) * env * volume
        return np.clip(result, -1, 1).astype(np.float32)

    # ─── PITCH SHIFT UTILITY ─────────────────────────────────────

    def _pitch_shift(self, audio: np.ndarray, semitones: int) -> np.ndarray:
        """
        Shift pitch by resampling (simple approach).
        Positive = higher, negative = lower.
        """
        if semitones == 0:
            return audio
        ratio = 2.0 ** (semitones / 12.0)
        n_out = int(len(audio) / ratio)
        if n_out < 2:
            return audio
        indices = np.linspace(0, len(audio) - 1, n_out)
        return np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)
    
    # ─── SFX TYPE DISPATCHER ─────────────────────────────────────
    
    def _generate_sfx(self, sfx_type: str, volume: float = 0.3,
                       pitch_shift_semitones: int = 0) -> np.ndarray:
        """Generate a single SFX by type, optionally pitch-shifted"""
        generators = {
            'whoosh': self._generate_whoosh,
            'pop': self._generate_pop,
            'ding': self._generate_ding,
            'bass_drop': self._generate_bass_drop,
            'rise': self._generate_rise,
            'vinyl_scratch': self._generate_vinyl_scratch,
            'notification': self._generate_notification,
            'heartbeat': self._generate_heartbeat,
            'crowd_gasp': self._generate_crowd_gasp,
        }
        gen_func = generators.get(sfx_type, self._generate_pop)
        audio = gen_func(volume=volume)
        if pitch_shift_semitones != 0:
            audio = self._pitch_shift(audio, pitch_shift_semitones)
        return audio
    
    # ─── EVENT GENERATION ─────────────────────────────────────────
    
    def generate_from_captions(self, caption_lines, 
                                energy_peaks: List[float],
                                duration: float,
                                max_events: int = 20) -> List[SfxEvent]:
        """
        Auto-generate SFX events from caption data and audio energy.
        
        Strategy:
          - Pop at each new caption line (subtle)
          - Whoosh at significant pauses between lines
          - Ding at emotional/sentiment moments
          - Bass drop at energy peaks
        """
        print("  🔊 Generating SFX events...")
        events = []
        last_sfx_time = -1.0
        
        # 1. Pop for caption appearances (every 3rd caption to avoid spam)
        for i, line in enumerate(caption_lines):
            if i % 3 == 0 and line.start - last_sfx_time > 2.0:
                events.append(SfxEvent('pop', line.start, volume=0.18))
                last_sfx_time = line.start
        
        # 2. Whoosh for gaps between captions
        for i in range(1, len(caption_lines)):
            gap = caption_lines[i].start - caption_lines[i-1].end
            if gap > 0.8 and caption_lines[i].start - last_sfx_time > 2.0:
                events.append(SfxEvent('whoosh', caption_lines[i].start - 0.2, volume=0.15))
                last_sfx_time = caption_lines[i].start
        
        # 3. Ding for sentiment moments
        for line in caption_lines:
            if line.sentiment not in ('neutral',) and line.start - last_sfx_time > 3.0:
                events.append(SfxEvent('ding', line.start + 0.1, volume=0.12))
                last_sfx_time = line.start
        
        # 4. Bass drop at major energy peaks (top 3)
        if energy_peaks:
            # energy_peaks can be list of (time, energy) tuples or floats
            peak_times = []
            for p in energy_peaks:
                if isinstance(p, (list, tuple)):
                    peak_times.append(float(p[0]))
                else:
                    peak_times.append(float(p))
            peak_times.sort()
            top_peaks = peak_times[-3:] if len(peak_times) >= 3 else peak_times
            for pt in top_peaks:
                if all(abs(pt - e.timestamp) > 2.0 for e in events if e.sfx_type == 'bass_drop'):
                    events.append(SfxEvent('bass_drop', pt, volume=0.15))
        
        # Sort by time and limit
        events.sort(key=lambda e: e.timestamp)
        events = events[:max_events]
        
        print(f"  ✓ {len(events)} SFX events: "
              f"{sum(1 for e in events if e.sfx_type=='pop')} pop, "
              f"{sum(1 for e in events if e.sfx_type=='whoosh')} whoosh, "
              f"{sum(1 for e in events if e.sfx_type=='ding')} ding, "
              f"{sum(1 for e in events if e.sfx_type=='bass_drop')} bass")
        
        return events

    def generate_from_energy_and_segments(self,
                                           energy_peaks: List[float],
                                           duration: float,
                                           gemini_segments: list = None,
                                           max_events: int = 25) -> List[SfxEvent]:
        """
        Generate SFX events from audio energy peaks and Gemini segments.
        Used when narration mode is active (no caption_lines available).
        
        Creates a cinematic sound design:
          - Whoosh at segment transitions
          - Bass drop at high-energy moments
          - Rise before dramatic segments
          - Ding at important data points
          - Pop at regular intervals for rhythm
        """
        import random
        print("  🔊 Generating cinematic SFX from energy + segments...")
        events = []
        last_sfx_time = -2.0

        # 1. Whoosh at Gemini segment transitions
        if gemini_segments:
            for i, seg in enumerate(gemini_segments):
                t = seg.start
                if t > 0.5 and t - last_sfx_time > 2.0:
                    events.append(SfxEvent('whoosh', t - 0.2, volume=0.20))
                    last_sfx_time = t

        # 2. Bass drop at top energy peaks
        if energy_peaks:
            peak_times = []
            for p in energy_peaks:
                if isinstance(p, (list, tuple)):
                    peak_times.append(float(p[0]))
                else:
                    peak_times.append(float(p))
            peak_times.sort()
            top_peaks = peak_times[-5:] if len(peak_times) >= 5 else peak_times
            for pt in top_peaks:
                if pt - last_sfx_time > 2.5:
                    events.append(SfxEvent('bass_drop', pt, volume=0.18))
                    last_sfx_time = pt

        # 3. Rise before dramatic/hook segments
        if gemini_segments:
            for seg in gemini_segments:
                if getattr(seg, 'is_hook', False) or getattr(seg, 'zoom', 1.0) > 1.1:
                    t = seg.start - 0.5
                    if t > 0 and all(abs(t - e.timestamp) > 2.0 for e in events):
                        events.append(SfxEvent('rise', t, volume=0.15))

        # 4. Ding at regular intervals for rhythm (every 8-12s)
        t = 4.0
        while t < duration - 2.0:
            if all(abs(t - e.timestamp) > 2.0 for e in events):
                events.append(SfxEvent('ding', t, volume=0.10))
            t += random.uniform(8, 12)

        # 5. Pop at segment midpoints (subtle accent)
        if gemini_segments:
            for seg in gemini_segments[::2]:  # every other segment
                mid = (seg.start + seg.end) / 2
                if all(abs(mid - e.timestamp) > 1.5 for e in events):
                    events.append(SfxEvent('pop', mid, volume=0.15))

        events.sort(key=lambda e: e.timestamp)
        events = events[:max_events]

        print(f"  ✓ {len(events)} cinematic SFX: "
              f"{sum(1 for e in events if e.sfx_type=='whoosh')} whoosh, "
              f"{sum(1 for e in events if e.sfx_type=='bass_drop')} bass, "
              f"{sum(1 for e in events if e.sfx_type=='rise')} rise, "
              f"{sum(1 for e in events if e.sfx_type=='ding')} ding, "
              f"{sum(1 for e in events if e.sfx_type=='pop')} pop")

        return events

    def generate_from_json_metadata(self, sfx_metadata: List[dict],
                                     max_events: int = 30,
                                     sfx_advanced=None) -> List[SfxEvent]:
        """
        Generate SFX events from explicit JSON metadata timestamps.
        Allows AI or manual placement of SFX at precise millisecond timestamps.

        Expected format:
        [
            {"type": "whoosh", "timestamp": 2.5, "volume": 0.3},
            {"type": "bass_drop", "timestamp": 5.0, "volume": 0.2},
            {"type": "pop", "timestamp": 8.5},
            ...
        ]

        Supported types: whoosh, pop, ding, bass_drop, rise
        """
        print("  🔊 Loading SFX events from JSON metadata...")
        events = []
        valid_types = {'whoosh', 'pop', 'ding', 'bass_drop', 'rise',
                       'vinyl_scratch', 'notification', 'heartbeat', 'crowd_gasp'}

        for item in sfx_metadata[:max_events]:
            sfx_type = item.get('type', 'pop')
            if sfx_type not in valid_types:
                sfx_type = 'pop'  # fallback for unknown types

            timestamp = float(item.get('timestamp', 0))
            volume = float(item.get('volume', 0.25))
            volume = max(0.05, min(1.0, volume))  # clamp

            events.append(SfxEvent(sfx_type, timestamp, volume))

        events.sort(key=lambda e: e.timestamp)

        # Count by type
        type_counts = {}
        for e in events:
            type_counts[e.sfx_type] = type_counts.get(e.sfx_type, 0) + 1

        count_str = ', '.join(f"{c} {t}" for t, c in type_counts.items())
        print(f"  ✓ {len(events)} SFX from JSON metadata: {count_str}")
        return events

    # ─── RENDER SFX TRACK ─────────────────────────────────────────
    
    def render_sfx_track(self, events: List[SfxEvent], 
                          duration: float) -> Optional[str]:
        """
        Mix all SFX events into a single WAV file.
        
        Returns path to the mixed SFX WAV track, or None if no events.
        """
        if not events:
            return None
        
        sr = self.SAMPLE_RATE
        total_samples = int(sr * duration) + sr  # Extra 1s buffer
        mix = np.zeros(total_samples, dtype=np.float32)
        
        for event in events:
            sfx_audio = self._generate_sfx(event.sfx_type, event.volume)
            start_sample = int(event.timestamp * sr)
            
            if start_sample < 0:
                start_sample = 0
            
            end_sample = start_sample + len(sfx_audio)
            if end_sample > total_samples:
                sfx_audio = sfx_audio[:total_samples - start_sample]
                end_sample = total_samples
            
            if start_sample < total_samples:
                mix[start_sample:end_sample] += sfx_audio
        
        # Normalize to prevent clipping
        peak = np.max(np.abs(mix))
        if peak > 0.9:
            mix = mix * (0.9 / peak)
        
        # Write WAV
        output_path = os.path.join(self.output_dir, 'sfx_mix.wav')
        self._write_wav(output_path, mix, sr)
        
        print(f"  ✓ SFX track rendered → {os.path.basename(output_path)}")
        return output_path
    
    def _write_wav(self, path: str, data: np.ndarray, sample_rate: int):
        """Write float32 numpy array to 16-bit WAV"""
        # Convert float32 [-1, 1] to int16
        int_data = (data * 32767).astype(np.int16)
        
        with wave.open(path, 'w') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(sample_rate)
            wf.writeframes(int_data.tobytes())
    
    def cleanup(self):
        """Remove temporary SFX files"""
        import shutil
        if os.path.exists(self.output_dir):
            shutil.rmtree(self.output_dir, ignore_errors=True)
