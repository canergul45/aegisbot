# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Visual Engineering — The "Virtual Cameraman"

Handles:
  - Saliency-aware 9:16 cropping with smooth panning
  - Dynamic digital zoom on audio intensity spikes
  - Privacy face/plate blur coordinate generation
  - Color grading parameters
"""

import cv2
import numpy as np
from dataclasses import dataclass, field
from typing import List, Tuple, Optional
import subprocess
import json
import os


@dataclass
class CropWindow:
    """A single crop window at a specific timestamp"""
    timestamp: float       # seconds
    x: int                 # top-left x in source frame
    y: int                 # top-left y in source frame
    w: int                 # crop width
    h: int                 # crop height
    zoom: float = 1.0      # zoom factor (1.0 = no zoom)


@dataclass
class BlurRegion:
    """A region to blur (face/plate) at a specific time range"""
    start: float
    end: float
    x: int
    y: int
    w: int
    h: int
    blur_type: str = 'pixelate'  # 'pixelate' or 'boxblur'


class VisualEngineer:
    """
    Analyzes 16:9 footage and computes:
      1. Smooth crop trajectory for 9:16 output
      2. Zoom keyframes for intensity moments
      3. Blur masks for privacy regions
    """

    def __init__(self, source_path: str, fps: float = 30.0):
        self.source_path = source_path
        self.fps = fps

        # Source dimensions (filled by probe)
        self.src_w = 0
        self.src_h = 0
        self._probe()

        # 9:16 crop dimensions (maximum area within source)
        self.crop_h = self.src_h
        self.crop_w = int(self.crop_h * 9 / 16)
        if self.crop_w > self.src_w:
            self.crop_w = self.src_w
            self.crop_h = int(self.crop_w * 16 / 9)

        print(f"  📐 9:16 crop: {self.crop_w}×{self.crop_h}")

        # Analysis results
        self.crop_keyframes: List[CropWindow] = []
        self.blur_regions: List[BlurRegion] = []
        self.zoom_keyframes: List[Tuple[float, float]] = []  # (timestamp, zoom_factor)

    # ─── PROBE ────────────────────────────────────────────────────
    def _probe(self):
        """Get source video dimensions and fps"""
        result = subprocess.run([
            'ffprobe', '-v', 'quiet',
            '-select_streams', 'v:0',
            '-show_entries', 'stream=width,height,r_frame_rate',
            '-of', 'json', self.source_path
        ], capture_output=True, text=True)
        data = json.loads(result.stdout)
        stream = data['streams'][0]
        self.src_w = int(stream['width'])
        self.src_h = int(stream['height'])
        # Parse fps fraction
        rfr = stream.get('r_frame_rate', '30/1')
        if '/' in rfr:
            num, den = rfr.split('/')
            self.fps = float(num) / float(den)
        else:
            self.fps = float(rfr)
        print(f"  📐 Source: {self.src_w}×{self.src_h} @ {self.fps:.2f} fps")

    # ─── SALIENCY-AWARE CROPPING ──────────────────────────────────
    def analyze_saliency(self, sample_interval: float = 0.5,
                         use_face_bias: bool = True) -> List[CropWindow]:
        """
        Sample frames at `sample_interval` seconds.
        For each frame, compute saliency center using:
          1. OpenCV face detector (Haar) — strong bias toward faces
          2. Motion energy (frame differencing) — action tracking
          3. Center-weighted fallback

        Returns smooth crop keyframes.
        """
        print("  🎯 Analyzing saliency for smart crop...")

        cap = cv2.VideoCapture(self.source_path)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open video: {self.source_path}")

        face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
        )

        frame_interval = int(self.fps * sample_interval)
        frame_idx = 0
        prev_gray = None
        raw_centers = []  # (timestamp, center_x)

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % frame_interval == 0:
                timestamp = frame_idx / self.fps
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                center_x = self.src_w // 2  # default: center

                # 1. Face detection bias
                if use_face_bias:
                    faces = face_cascade.detectMultiScale(
                        gray, scaleFactor=1.15, minNeighbors=4,
                        minSize=(40, 40)
                    )
                    if len(faces) > 0:
                        # Weighted average of face centers
                        fx_sum = sum((x + w // 2) * w * h for x, y, w, h in faces)
                        area_sum = sum(w * h for _, _, w, h in faces)
                        center_x = int(fx_sum / area_sum) if area_sum > 0 else center_x

                # 2. Motion energy bias
                elif prev_gray is not None:
                    diff = cv2.absdiff(prev_gray, gray)
                    _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
                    moments = cv2.moments(thresh)
                    if moments['m00'] > 1000:
                        center_x = int(moments['m10'] / moments['m00'])

                prev_gray = gray.copy()
                raw_centers.append((timestamp, center_x))

            frame_idx += 1

        cap.release()

        if not raw_centers:
            # Fallback: center crop
            cx = (self.src_w - self.crop_w) // 2
            self.crop_keyframes = [CropWindow(0.0, cx, 0, self.crop_w, self.crop_h)]
            return self.crop_keyframes

        # 3. Smooth the trajectory (exponential moving average)
        smoothed = self._smooth_trajectory(raw_centers)

        # 4. Convert centers → CropWindows
        self.crop_keyframes = []
        for timestamp, cx in smoothed:
            x = int(cx - self.crop_w / 2)
            x = max(0, min(x, self.src_w - self.crop_w))
            y = (self.src_h - self.crop_h) // 2
            self.crop_keyframes.append(
                CropWindow(timestamp, x, y, self.crop_w, self.crop_h)
            )

        print(f"  ✓ Generated {len(self.crop_keyframes)} crop keyframes")
        return self.crop_keyframes

    def _smooth_trajectory(self, raw: List[Tuple[float, int]],
                           alpha: float = 0.15) -> List[Tuple[float, int]]:
        """Exponential moving average to prevent jerky panning"""
        smoothed = []
        prev_cx = raw[0][1]
        for ts, cx in raw:
            prev_cx = int(alpha * cx + (1 - alpha) * prev_cx)
            smoothed.append((ts, prev_cx))
        return smoothed

    # ─── DYNAMIC ZOOM ────────────────────────────────────────────
    def compute_zoom_keyframes(self, audio_peaks: List[Tuple[float, float]],
                                zoom_min: float = 1.0,
                                zoom_max: float = 1.15,
                                peak_threshold: float = 0.75) -> List[Tuple[float, float]]:
        """
        Takes audio peak data [(timestamp, normalized_amplitude)] and
        generates zoom keyframes. Peaks above threshold get zoom_max,
        others get zoom_min.
        """
        print("  🔎 Computing zoom keyframes from audio energy...")
        self.zoom_keyframes = []
        for ts, amp in audio_peaks:
            if amp >= peak_threshold:
                self.zoom_keyframes.append((ts, zoom_max))
            else:
                self.zoom_keyframes.append((ts, zoom_min))

        # Smooth zoom transitions
        smoothed = []
        prev_z = zoom_min
        alpha = 0.2
        for ts, z in self.zoom_keyframes:
            prev_z = alpha * z + (1 - alpha) * prev_z
            smoothed.append((ts, round(prev_z, 3)))
        self.zoom_keyframes = smoothed

        zoom_count = sum(1 for _, z in self.zoom_keyframes if z > 1.02)
        print(f"  ✓ {zoom_count} active zoom points detected")
        return self.zoom_keyframes

    # ─── PRIVACY BLUR ─────────────────────────────────────────────
    def detect_privacy_regions(self, sample_interval: float = 1.0,
                                detect_faces: bool = True,
                                detect_plates: bool = False) -> List[BlurRegion]:
        """
        Scan video for faces (and optionally plates).
        Returns time-ranged blur regions.
        """
        print("  🔒 Scanning for privacy regions...")

        cap = cv2.VideoCapture(self.source_path)
        face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
        )

        frame_interval = int(self.fps * sample_interval)
        frame_idx = 0
        active_regions = {}  # track_id -> BlurRegion (in progress)

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % frame_interval == 0:
                timestamp = frame_idx / self.fps
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

                detections = []

                if detect_faces:
                    faces = face_cascade.detectMultiScale(
                        gray, scaleFactor=1.1, minNeighbors=5,
                        minSize=(30, 30)
                    )
                    for (x, y, w, h) in faces:
                        # Add padding
                        pad = int(w * 0.2)
                        detections.append(BlurRegion(
                            start=timestamp,
                            end=timestamp + sample_interval,
                            x=max(0, x - pad),
                            y=max(0, y - pad),
                            w=w + 2 * pad,
                            h=h + 2 * pad,
                            blur_type='pixelate'
                        ))

                self.blur_regions.extend(detections)

            frame_idx += 1

        cap.release()

        # Merge overlapping time regions
        self.blur_regions = self._merge_blur_regions(self.blur_regions)
        print(f"  ✓ Found {len(self.blur_regions)} privacy regions")
        return self.blur_regions

    def _merge_blur_regions(self, regions: List[BlurRegion],
                            time_gap: float = 0.5) -> List[BlurRegion]:
        """Merge temporally close blur regions for the same area"""
        if not regions:
            return []

        # Sort by start time
        regions.sort(key=lambda r: r.start)
        merged = [regions[0]]

        for r in regions[1:]:
            last = merged[-1]
            # If same general area and close in time, extend
            if (r.start - last.end < time_gap and
                abs(r.x - last.x) < 100 and abs(r.y - last.y) < 100):
                last.end = max(last.end, r.end)
                # Expand bounding box
                last.x = min(last.x, r.x)
                last.y = min(last.y, r.y)
                last.w = max(last.x + last.w, r.x + r.w) - last.x
                last.h = max(last.y + last.h, r.y + r.h) - last.y
            else:
                merged.append(r)

        return merged

    # ─── COLOR GRADE PARAMS ───────────────────────────────────────
    @staticmethod
    def get_color_grade_filter(contrast: float = 1.10,
                                saturation: float = 1.15,
                                brightness: float = 0.02) -> str:
        """Returns FFmpeg eq filter string for 'pop' color grade"""
        return f"eq=contrast={contrast}:saturation={saturation}:brightness={brightness}"

    # ─── GET INTERPOLATED CROP AT TIMESTAMP ───────────────────────
    def get_crop_at(self, timestamp: float) -> CropWindow:
        """Interpolate crop position at any timestamp"""
        if not self.crop_keyframes:
            cx = (self.src_w - self.crop_w) // 2
            return CropWindow(timestamp, cx, 0, self.crop_w, self.crop_h)

        # Find surrounding keyframes
        prev_kf = self.crop_keyframes[0]
        next_kf = self.crop_keyframes[-1]

        for i, kf in enumerate(self.crop_keyframes):
            if kf.timestamp > timestamp:
                next_kf = kf
                prev_kf = self.crop_keyframes[max(0, i - 1)]
                break
        else:
            prev_kf = self.crop_keyframes[-1]
            next_kf = prev_kf

        # Linear interpolation
        if next_kf.timestamp == prev_kf.timestamp:
            t = 0
        else:
            t = (timestamp - prev_kf.timestamp) / (next_kf.timestamp - prev_kf.timestamp)
            t = max(0, min(1, t))

        x = int(prev_kf.x + t * (next_kf.x - prev_kf.x))
        y = int(prev_kf.y + t * (next_kf.y - prev_kf.y))

        # Apply zoom if available
        zoom = 1.0
        for zts, zf in self.zoom_keyframes:
            if abs(zts - timestamp) < 0.5:
                zoom = zf
                break

        return CropWindow(timestamp, x, y, self.crop_w, self.crop_h, zoom)
