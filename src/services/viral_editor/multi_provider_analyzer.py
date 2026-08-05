# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Multi-Provider AI Analyzer — Free Vision API Cascade

Tries multiple free AI providers in order:
  1. Sambanova  (Llama 4 Scout — very fast, high quota)
  2. SiliconFlow (DeepSeek-VL / Qwen-VL — good quality)
  3. OpenRouter  (Free model pool — Gemma-3, Llama 4, Qwen-VL)
  4. Gemini      (Classic File API fallback — uses existing credits)

Providers 1-3 use OpenAI-compatible chat completions with base64 video
frames.  Provider 4 delegates to the existing GeminiAnalyzer.

Usage:
    from src.services.viral_editor.multi_provider_analyzer import MultiProviderAnalyzer
    analyzer = MultiProviderAnalyzer()
    manifest = analyzer.analyze_video("input.mp4")
"""

import os
import json
import time
import base64
import subprocess
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

from .phantom_mask import phantom_open, init_phantom

from .gemini_analyzer import (
    GeminiAnalyzer,
    GeminiManifest,
    GeminiSegment,
    GeminiEmojiDirective,
    GeminiBlurRegion,
    NarrationLine,
    VisualEffect,
    HookEngineering,
    AudioMixRecommendation,
    TextOverlayMoment,
    NarrativeLanguageCheck,
    MonetizationFlags,
    FingerprintEvasionRecommendation,
    EmojiChoreography,
    SfxAdvanced,
    ANALYSIS_PROMPT,
    GEMINI_API_KEYS,
)


# ═══════════════════════════════════════════════════════════════════
#  PROVIDER CONFIGURATIONS
# ═══════════════════════════════════════════════════════════════════

@dataclass
class ProviderConfig:
    """Configuration for a single AI provider."""
    name: str
    base_url: str
    api_keys: List[str]
    models: List[str]
    max_images: int = 12          # max frames to send per request
    max_tokens: int = 16384
    temperature: float = 0.2
    supports_json_mode: bool = False   # Whether provider supports response_format=json
    extra_headers: Dict[str, str] = field(default_factory=dict)


# ── Provider Definitions ──────────────────────────────────────────
# Ranked by speed test (fastest first). Keys loaded from api/secrets.json.
# No sleeps — instant failover on error.

# 5th: HuggingFace  (❌ credits depleted on both keys)
HUGGINGFACE_CONFIG = ProviderConfig(
    name="HuggingFace",
    base_url="https://router.huggingface.co/v1",
    api_keys=[],
    models=[
        "google/gemma-3-27b-it",                     # 5.1s — FASTEST overall
    ],
    max_images=8,
    max_tokens=8192,       # HF limits gemma-3-27b to 8192 max_completion_tokens
    supports_json_mode=False,
)

# 🥇 1st Place: OpenRouter  (free vision models — sorted by 2026-02-19 test)
OPENROUTER_CONFIG = ProviderConfig(
    name="OpenRouter",
    base_url="https://openrouter.ai/api/v1",
    api_keys=[],
    models=[
        # ✅ WORKING NOW (2026-02-19 17:15 test) - Key #4,5,6,7 working
        "nvidia/nemotron-nano-12b-v2-vl:free",        # ⚡ 1.1s — FASTEST!
        "google/gemma-3-4b-it:free",                  # ⚡ 1.4s — fast + good
        "google/gemma-3-12b-it:free",                 # 3.6s — mid quality
        # ── Below: 429 Rate Limited on all keys ──
        "google/gemma-3-27b-it:free",                 # 429 (best quality when works)
        "qwen/qwen3-4b:free",                         # 429 rate limited
        # ── Below: broken ──
        "meta-llama/llama-4-scout:free",              # ❌ 404 model not found
    ],
    max_images=10,
    max_tokens=16384,
    supports_json_mode=False,
    extra_headers={
        "HTTP-Referer": "https://github.com/viral-editor",
        "X-Title": "ViralAutoEditor",
    },
)

# 🥈 2nd Place: Sambanova  (1s — reliable free backup)
SAMBANOVA_CONFIG = ProviderConfig(
    name="Sambanova",
    base_url="https://api.sambanova.ai/v1",
    api_keys=[],
    models=[
        "Llama-3.2-11B-Vision-Instruct",             # ✅ 1s — WORKING (tested 2026-02-20)
        "Llama-4-Maverick-17B-128E-Instruct",        # ⚠️ often 429 rate limited
    ],
    max_images=10,
    max_tokens=16384,
    supports_json_mode=False,
)

# ── GROQ — Ultra fast, FREE vision (Llama-4 Scout ⚡221ms!) ──
GROQ_CONFIG = ProviderConfig(
    name="Groq",
    base_url="https://api.groq.com/openai/v1",
    api_keys=[],
    models=[
        "meta-llama/llama-4-scout-17b-16e-instruct",   # ⚡ 221ms VISION - FASTEST!
        "meta-llama/llama-4-maverick-17b-128e-instruct",  # 583ms VISION - better quality
    ],
    max_images=5,   # Groq limit! 10 gives "Too many images" error
    max_tokens=8192,  # Groq limit! 16384 gives HTTP 400
    supports_json_mode=False,
    extra_headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Origin": "https://console.groq.com",
        "Referer": "https://console.groq.com/",
        "Sec-Fetch-Mode": "cors",
    },
)

# ── TOGETHER AI — FREE tier with vision models ──
TOGETHER_CONFIG = ProviderConfig(
    name="Together",
    base_url="https://api.together.xyz/v1",
    api_keys=[],
    models=[
        "meta-llama/Llama-3.2-90B-Vision-Instruct-Turbo",  # 🔥 Best
        "meta-llama/Llama-3.2-11B-Vision-Instruct-Turbo",  # ⚡ Fast
        "meta-llama/Llama-Vision-Free",                     # Free forever
    ],
    max_images=8,
    max_tokens=16384,
    supports_json_mode=False,
)

# ── HYPERBOLIC — FREE vision with Qwen2-VL ──
HYPERBOLIC_CONFIG = ProviderConfig(
    name="Hyperbolic",
    base_url="https://api.hyperbolic.xyz/v1",
    api_keys=[],
    models=[
        "Qwen/Qwen2-VL-72B-Instruct",                 # 🔥 Top tier vision
        "Qwen/Qwen2-VL-7B-Instruct",                  # ⚡ Faster
    ],
    max_images=8,
    max_tokens=16384,
    supports_json_mode=False,
)

# ── FIREWORKS AI — FREE tier (text-only but working!) ──
FIREWORKS_CONFIG = ProviderConfig(
    name="Fireworks",
    base_url="https://api.fireworks.ai/inference/v1",
    api_keys=[],
    models=[
        "accounts/fireworks/models/llama-v3p3-70b-instruct",   # ✅ WORKING - 867ms (text only)
    ],
    max_images=0,  # Text-only - use for script QC, not video analysis
    max_tokens=16384,
    supports_json_mode=False,
)

# ── CEREBRAS — Ultra fast inference (text only, QC/script backup) ──
CEREBRAS_CONFIG = ProviderConfig(
    name="Cerebras",
    base_url="https://api.cerebras.ai/v1",
    api_keys=[],
    models=[
        "llama-3.3-70b",                              # ⚡ Extremely fast
    ],
    max_images=0,  # Text only - for script QC, not video analysis
    max_tokens=16384,
    supports_json_mode=False,
)

# 5th: SiliconFlow  (vision model pool — testing all available)
SILICONFLOW_CONFIG = ProviderConfig(
    name="SiliconFlow",
    base_url="https://api.siliconflow.cn/v1",
    api_keys=[],
    models=[
        # Qwen VL series
        "Qwen/Qwen2.5-VL-72B-Instruct",
        "Qwen/Qwen2.5-VL-32B-Instruct",
        "Qwen/Qwen2.5-VL-7B-Instruct",
        "Pro/Qwen/Qwen2.5-VL-7B-Instruct",
        "Qwen/Qwen2-VL-72B-Instruct",
        "Qwen/QVQ-72B-Preview",
        # InternVL series
        "OpenGVLab/InternVL2.5-78B",
        "OpenGVLab/InternVL2-26B",
        "OpenGVLab/InternVL2-8B",
        # DeepSeek VL
        "deepseek-ai/DeepSeek-VL2",
        "deepseek-ai/deepseek-vl2",
        # Qwen2 VL (not 2.5)
        "Qwen/Qwen2-VL-7B-Instruct",
        # GLM-4 vision
        "THUDM/glm-4-9b-chat",
        # Llama vision
        "meta-llama/Llama-3.2-90B-Vision-Instruct",
        "meta-llama/Llama-3.2-11B-Vision-Instruct",
    ],
    max_images=8,
    max_tokens=16384,
    supports_json_mode=False,
)

# Master ordered list — Vision providers for video analysis
# Runtime: run_provider_health_check() reorders based on live ping results.
# NOTE: Groq needs browser headers (already in extra_headers) to bypass Cloudflare
ALL_PROVIDERS: List[ProviderConfig] = [
    GROQ_CONFIG,          # ✅ 221ms Llama-4-Scout VISION - FASTEST! (3 keys)
    SAMBANOVA_CONFIG,     # ✅ WORKING - 1.5s Llama-4-Maverick VISION
    OPENROUTER_CONFIG,    # Currently 429 rate limited - may recover
    # Gemini = final fallback (uses credits, handled in analyze_video)
]


# ═══════════════════════════════════════════════════════════════════
#  PROVIDER HEALTH CHECK — run before each edit
# ═══════════════════════════════════════════════════════════════════

def _ping_key(provider: ProviderConfig, key_idx: int, api_key: str,
              model: str, results: list, timeout: int = 10) -> None:
    """Send a minimal text-only ping with fingerprint randomization (no proxy)."""
    import ssl
    import random as _rnd
    from .phantom_mask import _randomize_fingerprint, _USER_AGENTS
    
    name = provider.name
    url = provider.base_url.rstrip('/') + '/chat/completions'
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "Reply with just: OK"}],
        "max_tokens": 8,
        "temperature": 0.0,
    }).encode('utf-8')
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        **provider.extra_headers,
    }
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=payload, headers=headers, method='POST')
        # Fingerprint randomization only (no proxy)
        _randomize_fingerprint(req)
        
        # Direct connection with SSL
        ctx = ssl.create_default_context()
        handler = urllib.request.HTTPSHandler(context=ctx)
        opener = urllib.request.build_opener(handler)
        
        resp = opener.open(req, timeout=timeout)
        body = resp.read().decode('utf-8', errors='replace')
        latency = time.time() - t0
        parsed = json.loads(body)
        choices = parsed.get('choices') or []
        content = (choices[0].get('message', {}).get('content', '') if choices else '')
        ok = bool(content)
        results.append({
            "provider": name, "key_idx": key_idx, "api_key": api_key,
            "model": model, "ok": ok, "latency": latency, "error": None,
        })
    except Exception as e:
        latency = time.time() - t0
        err_str = str(e)[:80]
        status_code = getattr(e, 'code', None)
        results.append({
            "provider": name, "key_idx": key_idx, "api_key": api_key,
            "model": model, "ok": False, "latency": latency,
            "error": f"HTTP {status_code}" if status_code else err_str,
        })


def run_provider_health_check(providers: Optional[List[ProviderConfig]] = None,
                               timeout: int = 10) -> None:
    """
    Her editten önce çağrılır.

    OpenRouter: 7 key × 6 model = 42 kombinasyon — TÜMÜ paralel test edilir.
                Key sırası sabit (key1→key7). Her key için modeller random.
    Diğerleri : 1 key × 1 model (ilk model).

    Sonuç:
      - Her key için çalışan modeller öne alınır.
      - Çalışan key'ler (en az 1 çalışan modeli olan) öne alınır.
      - ALL_PROVIDERS: çalışan provider'lar öne, en hızlısı en önde.

    Çıktı örneği:
      🔍 PROVIDER HEALTH CHECK (43 test, paralel, timeout=10s)
      ──────────────────────────────────────────────────
      OpenRouter key1 → ✅ nvidia/nemotron-nano…  1.3s  ✅ gemma-3-4b…  2.1s  ❌ gemma-3-12b [429] …
      OpenRouter key2 → ❌ tüm modeller [429]
      Sambanova  key1 → ✅ Llama-4-Maverick…      9.2s
      ──────────────────────────────────────────────────
      ✅ 8 çalışıyor  ❌ 35 bozuk
      📊 Sıralama: OpenRouter → Sambanova → Gemini(fallback)
    """
    import threading
    import random as _random

    target_providers = [p for p in (providers or ALL_PROVIDERS) if p.api_keys]
    if not target_providers:
        print("  ⚠️  Health check: hiç provider key'i yok, atlanıyor")
        return

    # ── Build test jobs ────────────────────────────────────────────
    # OpenRouter → all keys × all models (42 combos)
    # Others    → all keys × first model only
    jobs = []  # (provider, key_idx, api_key, model)
    for prov in target_providers:
        if not prov.models:
            continue
        if prov.name == "OpenRouter":
            # Full matrix: key sırası sabit, model sırası her key için random
            shuffled = list(prov.models)
            for ki, key in enumerate(prov.api_keys):
                _random.shuffle(shuffled)
                for model in shuffled:
                    jobs.append((prov, ki, key, model))
        else:
            # Single model per key for other providers
            test_model = prov.models[0]
            for ki, key in enumerate(prov.api_keys):
                jobs.append((prov, ki, key, test_model))

    total = len(jobs)
    print(f"\n🔍 PROVIDER HEALTH CHECK ({total} test, paralel, timeout={timeout}s)")
    print("─" * 50)

    # ── Run all in parallel ────────────────────────────────────────
    results: list = []
    lock = threading.Lock()

    def _safe_ping(prov, ki, key, model):
        r: list = []
        _ping_key(prov, ki, key, model, r, timeout)
        with lock:
            results.extend(r)

    threads = [
        threading.Thread(target=_safe_ping, args=(prov, ki, key, model), daemon=True)
        for (prov, ki, key, model) in jobs
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=timeout + 3)

    # ── Build lookup structures ────────────────────────────────────
    # by_provider_key[(pname, key_idx)] = list of results
    by_provider_key: Dict[tuple, list] = {}
    for r in results:
        k = (r["provider"], r["key_idx"])
        by_provider_key.setdefault(k, []).append(r)

    # by_provider[pname] = all results
    by_provider: Dict[str, list] = {}
    for r in results:
        by_provider.setdefault(r["provider"], []).append(r)

    # ── Print: one line per key, model results inline ──────────────
    for prov in target_providers:
        pname = prov.name
        for ki in range(len(prov.api_keys)):
            key_results = by_provider_key.get((pname, ki), [])
            if not key_results:
                continue
            key_label = f"key{ki+1}"
            ok_results  = sorted([r for r in key_results if r["ok"]],
                                  key=lambda x: x["latency"])
            bad_results = [r for r in key_results if not r["ok"]]

            parts = []
            for r in ok_results:
                m = r["model"].split("/")[-1][:22]
                parts.append(f"✅ {m} {r['latency']:.1f}s")
            # summarise failures (avoid wall of text)
            if bad_results:
                errors = {}
                for r in bad_results:
                    e = r["error"] or "timeout"
                    errors[e] = errors.get(e, 0) + 1
                for e, cnt in errors.items():
                    parts.append(f"❌ {cnt}× [{e}]")

            line = f"  {pname:<12} {key_label} → " + "  ".join(parts)
            print(line)

    ok_count  = sum(1 for r in results if r["ok"])
    fail_count = len(results) - ok_count
    print(f"  {'─'*46}")
    print(f"  ✅ {ok_count} çalışıyor  ❌ {fail_count} bozuk  (toplam {len(results)} test)")

    # ── Re-sort keys within each provider: working keys first ──────
    # A key is "working" if it has at least one ok result.
    # Among working keys, sort by best (lowest) latency of ok results.
    # CRITICAL: Remove broken keys/models to avoid wasting time on them!
    for prov in target_providers:
        pname = prov.name
        key_latencies = []  # (latency_or_9999, key_idx, api_key)
        for ki, api_key in enumerate(prov.api_keys):
            pres = by_provider_key.get((pname, ki), [])
            ok_pres = [r for r in pres if r["ok"]]
            best_lat = min(r["latency"] for r in ok_pres) if ok_pres else 9999.0
            key_latencies.append((best_lat, ki, api_key))
        key_latencies.sort(key=lambda x: x[0])  # working (low lat) first
        
        # ── ONLY KEEP WORKING KEYS (remove broken ones) ──
        working_keys = [(lat, ki, key) for lat, ki, key in key_latencies if lat < 9999]
        if working_keys:
            prov.api_keys = [key for (_, _, key) in working_keys]
            print(f"  🔀 {pname}: {len(working_keys)} çalışan key tutuldu (broken kaldırıldı)")
        else:
            # No working keys → clear api_keys so provider is skipped
            prov.api_keys = []
            print(f"  ⚠️  {pname}: HİÇ çalışan key yok → provider devre dışı")

        # Re-sort models within this provider: working (fastest) models first
        # Aggregate latency across all keys for each model
        model_lat: Dict[str, float] = {}
        for r in by_provider.get(pname, []):
            m = r["model"]
            if r["ok"]:
                if m not in model_lat or r["latency"] < model_lat[m]:
                    model_lat[m] = r["latency"]
        if model_lat:
            # ── ONLY KEEP WORKING MODELS ──
            working_models = sorted(model_lat, key=lambda m: model_lat[m])
            prov.models = working_models  # REMOVE broken models entirely
            top = working_models[0].split("/")[-1][:30]
            print(f"  🔀 {pname}: en hızlı model → {top} ({model_lat[working_models[0]]:.1f}s)")
        elif prov.api_keys:
            # Has keys but no working models? Clear it
            prov.api_keys = []
            print(f"  ⚠️  {pname}: HİÇ çalışan model yok → provider devre dışı")

    # ── Re-sort ALL_PROVIDERS: fastest-working provider first ──────
    def _provider_score(prov: ProviderConfig) -> float:
        pres = [r for r in by_provider.get(prov.name, []) if r["ok"]]
        return min(r["latency"] for r in pres) if pres else 9999.0

    ALL_PROVIDERS.sort(key=_provider_score)
    working_names = [p.name for p in ALL_PROVIDERS if _provider_score(p) < 9999]
    print(f"  📊 Sıralama: {' → '.join(working_names) or 'YOK'} → Gemini(fallback)")
    print()


# ═══════════════════════════════════════════════════════════════════
#  FRAME EXTRACTION
# ═══════════════════════════════════════════════════════════════════

def extract_video_frames(video_path: str,
                          num_frames: int = 6,
                          max_width: int = 512) -> List[str]:  # FAST: smaller frames
    """
    Extract evenly-spaced frames from a video as base64 JPEG strings.

    Args:
        video_path: Path to video file
        num_frames: Number of frames to extract
        max_width: Max width to scale frames (saves tokens)

    Returns:
        List of base64-encoded JPEG strings
    """
    # Get video duration
    probe = subprocess.run([
        'ffprobe', '-v', 'quiet',
        '-show_entries', 'format=duration',
        '-of', 'json', video_path
    ], capture_output=True, text=True)
    duration = float(json.loads(probe.stdout)['format']['duration'])

    # Calculate timestamps for evenly-spaced frames
    interval = duration / (num_frames + 1)
    timestamps = [interval * (i + 1) for i in range(num_frames)]

    temp_dir = os.path.join(os.path.dirname(video_path) or '.', '_frames_tmp')
    os.makedirs(temp_dir, exist_ok=True)

    frames_b64 = []
    for idx, ts in enumerate(timestamps):
        frame_path = os.path.join(temp_dir, f'frame_{idx:03d}.jpg')
        subprocess.run([
            'ffmpeg', '-y', '-ss', f'{ts:.2f}',
            '-i', video_path,
            '-frames:v', '1',
            '-vf', f'scale={max_width}:-2',
            '-q:v', '4',          # JPEG quality (lower = better, 2-5 good)
            frame_path,
            '-loglevel', 'quiet'
        ], check=True)

        if os.path.exists(frame_path):
            with open(frame_path, 'rb') as f:
                b64 = base64.b64encode(f.read()).decode('utf-8')
            frames_b64.append(b64)
            os.remove(frame_path)

    # Cleanup temp dir
    try:
        os.rmdir(temp_dir)
    except OSError:
        pass

    return frames_b64


# ═══════════════════════════════════════════════════════════════════
#  MULTI-PROVIDER ANALYZER
# ═══════════════════════════════════════════════════════════════════

class MultiProviderAnalyzer:
    """
    Cascading AI video analyzer.

    Extracts frames from the video and tries free providers in order.
    On quota / rate-limit errors, falls back to the next provider.
    Final fallback is Gemini File API (existing implementation).

    Usage:
        analyzer = MultiProviderAnalyzer()
        manifest = analyzer.analyze_video("input.mp4")
    """

    # ── Class-level: health check runs ONCE, shared across instances ─
    _health_checked: bool = False
    _last_health_check: float = 0.0
    _HEALTH_CHECK_COOLDOWN: float = 120.0   # re-check at most every 2 min

    # ━━━ LAST WORKING STATE — Akıllı Hafıza ━━━━━━━━━━━━━━━━━━━━━━━━
    # Son başarılı provider/model/key_idx. Sonraki video için ÖNCE bunu dene!
    _last_working: Dict[str, Any] = {
        "provider": None,   # "Groq" 
        "model": None,      # "meta-llama/llama-4-scout-17b-16e-instruct"
        "key_idx": 0,       # index in provider.api_keys
        "timestamp": 0.0,   # when it worked
    }
    _LAST_WORKING_TTL: float = 600.0  # 10 dakika geçerli

    def __init__(self,
                 providers: Optional[List[ProviderConfig]] = None,
                 gemini_api_keys: Optional[List[str]] = None,
                 num_frames: int = 6):  # FAST: 6 frames enough for analysis
        """
        Args:
            providers: Ordered list of provider configs (default: ALL_PROVIDERS)
            gemini_api_keys: Gemini API keys for fallback
            num_frames: Number of frames to extract from video
        """
        self.gemini_api_keys = gemini_api_keys or list(GEMINI_API_KEYS)
        self.num_frames = num_frames
        self._clip_duration = 0.0
        self._clip_offset = 0.0
        self._successful_provider = ""
        self._successful_model = ""
        self._failed_models: set = set()

        # ── Auto-preflight: first instance triggers full health check ──
        if not MultiProviderAnalyzer._health_checked:
            self._run_preflight()
        self.providers = [p for p in ALL_PROVIDERS if p.api_keys]

    # ──────────────────────────────────────────────────────────────
    #  PREFLIGHT: parallel test of all models → sort → print table
    # ──────────────────────────────────────────────────────────────
    def _run_preflight(self):
        """Run full health check, sort providers/models by speed, print table."""
        run_provider_health_check(timeout=8)
        MultiProviderAnalyzer._health_checked = True
        MultiProviderAnalyzer._last_health_check = time.time()

    def _run_recheck(self, force: bool = False):
        """Quick re-check after 429. force=True bypasses cooldown."""
        elapsed = time.time() - MultiProviderAnalyzer._last_health_check
        if not force and elapsed < self._HEALTH_CHECK_COOLDOWN:
            print(f"  ⏭️  Re-check skipped ({elapsed:.0f}s < {self._HEALTH_CHECK_COOLDOWN:.0f}s cooldown)")
            return
        print(f"\n  🔄 {'FORCE' if force else '429'} re-check — running quick API test...")
        self._failed_models.clear()
        run_provider_health_check(timeout=6)
        MultiProviderAnalyzer._last_health_check = time.time()
        self.providers = [p for p in ALL_PROVIDERS if p.api_keys]

    def _save_last_working(self, provider_name: str, model: str, key_idx: int = 0):
        """Son çalışan provider/model'i kaydet — sonraki video için öncelik."""
        lw = MultiProviderAnalyzer._last_working
        lw["provider"] = provider_name
        lw["model"] = model
        lw["key_idx"] = key_idx
        lw["timestamp"] = time.time()
        print(f"  💾 Son çalışan kaydedildi: {provider_name}/{model.split('/')[-1]}")

    def _finalize_manifest(self, manifest: GeminiManifest) -> GeminiManifest:
        """Print summary and save last working state."""
        self._save_last_working(self._successful_provider, self._successful_model)
        self._print_analysis_summary(manifest)
        return manifest

    def _smart_quality_check(self, manifest: GeminiManifest) -> Optional[str]:
        """
        AKILLI QUALİTY GATE — Senaryo kalitesini 3 boyutta kontrol eder.
        
        Returns None if OK, or rejection reason string if failed.
        
        Kontroller:
        1. COVERAGE: Narration video süresinin en az %75'ini kapsamalı
        2. MIN_LINES: Her 4 saniyeye en az 1 satır (örn: 30sn = min 7 satır)
        3. HALÜSİNASYON: Başlıktaki ana kelimeler seslendirmede de geçmeli
        """
        if not manifest.narration_lines:
            return "Narration satırları YOK!"
        
        # ─── 1. COVERAGE CHECK (%75 minimum) ────────────────────────
        last_end = max(nl.end for nl in manifest.narration_lines)
        coverage = last_end / self._clip_duration if self._clip_duration > 0 else 0
        
        # Kısa videolar için daha esnek (25sn altı = %65 yeterli)
        min_coverage = 0.65 if self._clip_duration < 25 else 0.75
        
        if coverage < min_coverage:
            return (f"Narration çok KISA! {last_end:.1f}s / {self._clip_duration:.1f}s "
                    f"= {coverage*100:.0f}% (min {min_coverage*100:.0f}%)")
        
        # ─── 2. MINIMUM SATIR SAYISI ────────────────────────────────
        min_lines = max(4, int(self._clip_duration / 5.0))  # Her 5 saniyeye 1 satır
        actual_lines = len(manifest.narration_lines)
        
        if actual_lines < min_lines:
            return (f"Satır sayısı çok AZ! {actual_lines} satır "
                    f"(min {min_lines} satır, {self._clip_duration:.0f}sn video için)")
        
        # ─── 3. HALÜSİNASYON KONTROLÜ ───────────────────────────────
        # Başlıktaki ana kelimeler narration'da geçmeli
        title = manifest.youtube_title or ""
        if title:
            # Başlıktan anahtar kelimeleri çıkar (emoji ve özel karakterler hariç)
            import re
            title_clean = re.sub(r'[^\w\s]', '', title.lower())
            title_words = set(title_clean.split())
            
            # Türkçe stop words (bunlar aranmaz)
            stop_words = {
                'bir', 'bu', 've', 'ile', 'için', 'de', 'da', 'den', 'dan',
                'mi', 'mı', 'mu', 'mü', 'ne', 'nasıl', 'çok', 'en', 'her',
                'gibi', 'kadar', 'sonra', 'önce', 'olan', 'oldu', 'oluyor',
                'etti', 'ediyor', 'yapmak', 'yapıyor', 'yaptı', 'o', 'onu',
                'ona', 'bunu', 'şu', 'şunu', 'ki', 'ise', 'ya', 'ya da',
                'ama', 'fakat', 'ancak', 'değil', 'var', 'yok', 'daha',
            }
            
            # Anlamlı kelimeler (3+ karakter, stop word değil)
            key_words = {w for w in title_words 
                        if len(w) >= 3 and w not in stop_words}
            
            if key_words:
                # Tüm narration metinlerini birleştir
                all_narration = " ".join(nl.text.lower() for nl in manifest.narration_lines)
                all_narration_clean = re.sub(r'[^\w\s]', '', all_narration)
                
                # Kaç anahtar kelime eşleşiyor?
                matched = sum(1 for kw in key_words if kw in all_narration_clean)
                match_ratio = matched / len(key_words) if key_words else 1.0
                
                # En az %30 eşleşme olmalı (başlık 5 kelime ise en az 2 tane)
                if match_ratio < 0.30 and len(key_words) >= 3:
                    return (f"HALÜSİNASYON şüphesi! Başlık: '{title}' — "
                            f"Anahtar kelimelerden sadece {matched}/{len(key_words)} "
                            f"tanesi narration'da geçiyor")
        
        # ─── GEÇTI! ─────────────────────────────────────────────────
        return None

    @staticmethod
    def _apply_saved_ranking():
        """Load benchmark results and reorder ALL_PROVIDERS accordingly."""
        results_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "tools", "benchmark_results.json"
        )
        if not os.path.isfile(results_path):
            return

        try:
            with open(results_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (json.JSONDecodeError, IOError):
            return

        # Build provider → best latency mapping
        provider_best = {}
        provider_model_order = {}
        for r in data.get('results', []):
            if r.get('status') == 'ok':
                name = r['provider']
                lat = r.get('latency_ms', 99999)
                if name not in provider_best or lat < provider_best[name]:
                    provider_best[name] = lat
                if name not in provider_model_order:
                    provider_model_order[name] = []
                model = r.get('model', '')
                if model and model not in provider_model_order[name]:
                    provider_model_order[name].append(model)

        if not provider_best:
            return

        # Sort: working first (by best latency), failed last
        working = []
        failed = []
        for p in ALL_PROVIDERS:
            if p.name in provider_best:
                working.append((provider_best[p.name], p))
            else:
                failed.append(p)
        working.sort(key=lambda x: x[0])

        ALL_PROVIDERS.clear()
        ALL_PROVIDERS.extend([p for _, p in working] + failed)

        # Reorder models within each provider
        for p in ALL_PROVIDERS:
            if p.name in provider_model_order:
                ordered = provider_model_order[p.name]
                others = [m for m in p.models if m not in ordered]
                p.models = ordered + others

    def analyze_video(self, video_path: str,
                       max_size_mb: float = 18.0) -> GeminiManifest:
        """
        Analyze video using the best available free provider.

        AKILLI SIRALA (ÖNCELİK):
          0. SON ÇALIŞAN MODEL (kaydedilmişse ve TTL içindeyse) → TEK İSTEK!
          1. Health-check'ten gelen sıra (hıza göre)
          2. 429 aldıkça → hızlı recheck, sıralama güncelle
          3. Final fallback: Gemini File API
        """
        print("\n🤖 MULTI-PROVIDER AI ANALYSIS")
        print("─" * 50)

        # Get video duration for prompt injection
        probe = subprocess.run([
            'ffprobe', '-v', 'quiet',
            '-show_entries', 'format=duration',
            '-of', 'json', video_path
        ], capture_output=True, text=True)
        self._clip_duration = float(json.loads(probe.stdout)['format']['duration'])
        self._clip_offset = 0.0
        print(f"  📐 Video duration: {self._clip_duration:.1f}s")

        # ── Use ALL providers that have keys (health-check already sorted them) ──
        active_providers = [p for p in self.providers if p.api_keys]
        if active_providers:
            names = [p.name for p in active_providers]
            print(f"  📊 Provider sırası: {' → '.join(names)} → Gemini(fallback)")

        if active_providers:
            # Extract frames for vision API
            print(f"  🎞️  Extracting {self.num_frames} frames...")
            frames_b64 = extract_video_frames(
                video_path,
                num_frames=self.num_frames,
                max_width=720,
            )
            print(f"  ✓ {len(frames_b64)} frames extracted")

            # Build the prompt
            prompt_text = self._build_prompt()

            # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
            # PHASE 0: SON ÇALIŞAN MODELİ ÖNCE DENE (TEK REQUEST!)
            # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
            lw = MultiProviderAnalyzer._last_working
            lw_ttl_ok = (time.time() - lw.get("timestamp", 0)) < self._LAST_WORKING_TTL
            
            if lw.get("provider") and lw.get("model") and lw_ttl_ok:
                lw_prov = next((p for p in active_providers if p.name == lw["provider"]), None)
                if lw_prov and lw_prov.api_keys and lw["model"] in lw_prov.models:
                    key_idx = min(lw.get("key_idx", 0), len(lw_prov.api_keys) - 1)
                    print(f"\n  ⚡ SON ÇALIŞAN: {lw['provider']} / {lw['model'].split('/')[-1]} (önce bunu dene)")
                    
                    _t0 = time.time()
                    try:
                        result = self._openai_chat_vision(
                            base_url=lw_prov.base_url,
                            api_key=lw_prov.api_keys[key_idx],
                            model=lw["model"],
                            frames_b64=frames_b64[:lw_prov.max_images],
                            prompt=prompt_text,
                            max_tokens=lw_prov.max_tokens,
                            temperature=lw_prov.temperature,
                            supports_json_mode=lw_prov.supports_json_mode,
                            extra_headers=lw_prov.extra_headers,
                        )
                        print(f" ✓ {time.time()-_t0:.1f}s — SON ÇALIŞAN HALA ÇALIŞIYOR!")
                        
                        manifest = self._parse_manifest(result)
                        self._successful_provider = lw["provider"]
                        self._successful_model = lw["model"]
                        
                        # ━━━ AKILLI QUALİTY GATE ━━━
                        reject_reason = self._smart_quality_check(manifest)
                        if reject_reason:
                            print(f"  ⚠️  {reject_reason} — diğerlerini dene...")
                        else:
                            lw["timestamp"] = time.time()
                            return self._finalize_manifest(manifest)
                            
                    except (_QuotaError, _ModelNotFoundError, _JsonParseError, _ProviderError) as e:
                        print(f" → {type(e).__name__} ({time.time()-_t0:.1f}s)")
                        print(f"  ⚠️  Son çalışan model artık çalışmıyor, hızlı recheck...")
                        # Force immediate recheck (bypass cooldown)
                        self._run_recheck(force=True)
                        active_providers = [p for p in self.providers if p.api_keys]
                        # Clear last working since it failed
                        lw["provider"] = None
                        lw["model"] = None

            # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
            # PHASE 1: NORMAL SIRALAMA (health check order)
            # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
            _recheck_done = False
            for provider in active_providers:
                try:
                    raw_json = self._try_provider(provider, frames_b64, prompt_text)
                    if raw_json:
                        manifest = self._parse_manifest(raw_json)

                        # ━━━ AKILLI QUALİTY GATE: Coverage + Min Lines + Halüsinasyon ━━━
                        reject_reason = self._smart_quality_check(manifest)
                        if reject_reason:
                            print(f"  ⚠️  [{self._successful_model}] {reject_reason}")
                            continue

                        # ── BAŞARILI! Son çalışanı kaydet ──
                        return self._finalize_manifest(manifest)
                    else:
                        # _try_provider returned None = all keys 429'd
                        # ── AUTO-RECHECK: re-test all APIs, maybe some recovered ──
                        if not _recheck_done:
                            _recheck_done = True
                            self._run_recheck()
                            # Rebuild active list after recheck
                            rechecked = [p for p in self.providers
                                         if p.api_keys and p.name != provider.name]
                            for rp in rechecked:
                                try:
                                    raw_json = self._try_provider(rp, frames_b64, prompt_text)
                                    if raw_json:
                                        manifest = self._parse_manifest(raw_json)
                                        # Akıllı quality check
                                        reject = self._smart_quality_check(manifest)
                                        if reject:
                                            print(f"  ⚠️  {reject}")
                                            continue
                                        return self._finalize_manifest(manifest)
                                except Exception:
                                    continue
                except Exception as e:
                    print(f"  ❌ {provider.name} failed completely: {e}")
                    continue
                    
        else:
            print("  ⚠️  No free provider API keys configured — skipping to Gemini")

        # ── FALLBACK: Gemini File API ──────────────────────────────
        print(f"\n  🔄 Falling back to Gemini File API...")
        gemini = GeminiAnalyzer(api_keys=self.gemini_api_keys)
        manifest = gemini.analyze_video(video_path, max_size_mb=max_size_mb)
        self._successful_provider = "Gemini"
        self._successful_model = gemini._current_model
        return manifest

    def _build_prompt(self) -> str:
        """Build the analysis prompt with duration + anti-duplicate titles."""
        _used_titles_block = ""
        try:
            _done_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                      "batch_logs", "completed.json")
            if os.path.exists(_done_path):
                with open(_done_path, "r", encoding="utf-8") as _df:
                    _done = json.load(_df)
                _prev_titles = []
                for _v, _info in _done.items():
                    _out = _info.get("output", "")
                    if _out:
                        _tname = os.path.splitext(os.path.basename(_out))[0]
                        if _tname:
                            _prev_titles.append(_tname)
                if _prev_titles:
                    _titles_str = ", ".join(f"'{t}'" for t in _prev_titles)
                    _used_titles_block = (f"DAHA ÖNCE KULLANILAN BAŞLIKLAR (TEKRAR ETME!): "
                                          f"{_titles_str}. Bu başlıklardan farklı kelimeler, "
                                          f"farklı yapı ve farklı emoji kullan!")
        except Exception:
            pass

        return ANALYSIS_PROMPT.replace(
            "{VIDEO_DURATION_SEC}",
            f"{self._clip_duration:.1f}"
        ).replace(
            "{VIDEO_DURATION_MINUS2_SEC}",
            f"{max(1, self._clip_duration - 0.5):.1f}"
        ).replace(
            "{MAX_TOTAL_WORDS}",
            f"{int((max(1, self._clip_duration - 0.5)) * 2.5)}"
        ).replace(
            "{MIN_LINES_COUNT}",
            f"{max(5, int(self._clip_duration / 4.0))}"
        ).replace(
            "{USED_TITLES_BLOCK}",
            _used_titles_block
        )

    def _print_analysis_summary(self, manifest: GeminiManifest):
        """Print analysis completion summary."""
        print(f"\n  📊 Analysis Complete (provider: {self._successful_provider}, "
              f"model: {self._successful_model}):")
        print(f"     Language: {manifest.language}")
        print(f"     Virality Score: {manifest.virality_score}/100")
        print(f"     Segments: {len(manifest.segments)}")
        print(f"     Emoji Directives: {len(manifest.emoji_directives)}")
        if manifest.narration_lines:
            last_end = max(nl.end for nl in manifest.narration_lines)
            print(f"     Narration: {len(manifest.narration_lines)} lines "
                  f"(covers {last_end:.1f}s / {self._clip_duration:.1f}s)")
        if manifest.hook_segment:
            print(f"     Hook: {manifest.hook_segment.start:.1f}s–"
                  f"{manifest.hook_segment.end:.1f}s ({manifest.hook_segment.emoji})")

    def _try_provider(self, provider: ProviderConfig,
                       frames_b64: List[str],
                       prompt_text: str) -> Optional[dict]:
        """
        SIRALI KEY + SIRALI MODEL stratejisi.

        Key'ler sırayla denenir: key1 → key2 → key3 → ... → key7
        Modeller de sırayla: health check'ten gelen hız sırasına göre.

        - 429 alırsa → o key tükendi, HEMEN sonraki key'e geç
        - Timeout/JSON fail → model blacklist'e, sıradaki modele geç
        - 404 → model blacklist'e, sıradaki modele geç
        - Her key için max 1 model denemesi (health check'ten en hızlı olan)

        FAST-FAIL: İlk 3 key ardarda 429 alırsa → provider IP-blocked, atla.
        
        NOT: random.shuffle KALDIRILDI - health check sıralaması korunuyor!
        """

        print(f"\n  🌐 Trying {provider.name}...")

        # Limit frames to provider's max
        frames = frames_b64[:provider.max_images]

        # Available models (filter out known-broken ones)
        # Models are ALREADY sorted by speed from health check!
        available_models = [m for m in provider.models if m not in self._failed_models]
        if not available_models:
            available_models = list(provider.models)  # desperation: try all

        if not available_models or not provider.api_keys:
            return None

        consecutive_429 = 0
        max_model_tries_per_key = 2  # Health check geçen modelleri 2 kez dene

        for key_idx, api_key in enumerate(provider.api_keys):
            key_label = f"key{key_idx + 1}"

            # Use models IN ORDER (already sorted by health check - fastest first)
            # NO random.shuffle - respect the health check sorting!
            pool = [m for m in available_models if m not in self._failed_models]
            if not pool:
                pool = list(available_models)  # reset if all failed

            got_429_this_key = False

            for attempt in range(max_model_tries_per_key):
                if attempt >= len(pool):
                    break
                model = pool[attempt]

                print(f"  🧠 [{provider.name}][{key_label}] {model}...", end='', flush=True)
                _t0 = time.time()
                try:
                    result = self._openai_chat_vision(
                        base_url=provider.base_url,
                        api_key=api_key,
                        model=model,
                        frames_b64=frames,
                        prompt=prompt_text,
                        max_tokens=provider.max_tokens,
                        temperature=provider.temperature,
                        supports_json_mode=provider.supports_json_mode,
                        extra_headers=provider.extra_headers,
                    )
                    print(f" ✓ {time.time()-_t0:.1f}s")
                    self._successful_provider = provider.name
                    self._successful_model = model
                    return result

                except _QuotaError as e:
                    print(f" → 429 phantom-exhausted ({time.time()-_t0:.1f}s)")
                    got_429_this_key = True
                    # 429 after phantom evasion = key truly quota'd, next KEY
                    break

                except _ModelNotFoundError as e:
                    print(f" → 404 ({time.time()-_t0:.1f}s)")
                    self._failed_models.add(model)
                    # Try another random model with SAME key
                    continue

                except _JsonParseError as e:
                    print(f" → JSON fail ({time.time()-_t0:.1f}s)")
                    self._failed_models.add(model)
                    # Try another random model with SAME key
                    continue

                except _ProviderError as e:
                    elapsed = time.time() - _t0
                    print(f" → {e} ({elapsed:.1f}s)")
                    if elapsed > 14:
                        self._failed_models.add(model)
                    # Try another random model with SAME key
                    continue

            # Track consecutive 429s for fast-fail
            if got_429_this_key:
                consecutive_429 += 1
                if consecutive_429 >= 3:
                    print(f"  ⚡ {provider.name}: 3 key ardarda 429 → IP rate-limited, skipping")
                    return None  # Provider atla, zaman kaybetme
            else:
                consecutive_429 = 0  # reset on non-429

        print(f"  ❌ {provider.name}: Tüm key'ler tükendi ({len(provider.api_keys)} key)")
        return None

    def _openai_chat_vision(self,
                             base_url: str,
                             api_key: str,
                             model: str,
                             frames_b64: List[str],
                             prompt: str,
                             max_tokens: int = 16384,
                             temperature: float = 0.2,
                             supports_json_mode: bool = False,
                             extra_headers: Dict[str, str] = None,
                             ) -> dict:
        """
        Send a vision request using OpenAI-compatible chat completions API.

        Builds a multi-image message with the analysis prompt.
        Returns parsed JSON dict.

        Raises:
            _QuotaError: 429 / rate limit
            _ModelNotFoundError: 404
            _JsonParseError: Response isn't valid JSON
            _ProviderError: Other API errors
        """
        url = f"{base_url.rstrip('/')}/chat/completions"

        print(f"  🧠 Analyzing with {model}...")

        # Build content parts: frames + prompt text
        content_parts = []

        # Add frame context note
        content_parts.append({
            "type": "text",
            "text": (
                f"Below are {len(frames_b64)} evenly-spaced frames extracted from a "
                f"{self._clip_duration:.1f}-second video. Analyze the full video based "
                f"on these representative frames."
            ),
        })

        # Add each frame as an image
        for i, b64 in enumerate(frames_b64):
            content_parts.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{b64}",
                },
            })

        # Add the analysis prompt
        content_parts.append({
            "type": "text",
            "text": prompt,
        })

        # Build request payload
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": content_parts,
                }
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        if supports_json_mode:
            payload["response_format"] = {"type": "json_object"}

        data = json.dumps(payload).encode('utf-8')

        # Build headers
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        if extra_headers:
            headers.update(extra_headers)

        req = urllib.request.Request(url, data=data, method='POST')
        for k, v in headers.items():
            req.add_header(k, v)

        # ── PHANTOM MASK: fingerprint + proxy evasion on 429 ──────
        from .phantom_mask import _randomize_fingerprint, _pool as _phantom_pool
        import threading, ssl

        _HARD_TIMEOUT = 8   # seconds — FAST: if no response in 8s, model is dead
        _PROXY_RETRIES = 2  # extra proxy attempts on 429 before giving up

        def _fire_request(use_req, proxy_addr=None):
            """Execute a single HTTP request (direct or via proxy). Returns bytes or raises."""
            _box: list = [None]

            def _do():
                try:
                    ctx = ssl.create_default_context()
                    handlers = []
                    if proxy_addr:
                        handlers.append(urllib.request.ProxyHandler({
                            'http':  f'http://{proxy_addr}',
                            'https': f'http://{proxy_addr}',
                        }))
                        ctx.check_hostname = False
                        ctx.verify_mode = ssl.CERT_NONE
                    handlers.append(urllib.request.HTTPSHandler(context=ctx))
                    opener = urllib.request.build_opener(*handlers)
                    resp = opener.open(use_req, timeout=_HARD_TIMEOUT)
                    _box[0] = resp.read()
                except Exception as exc:
                    _box[0] = exc

            t = threading.Thread(target=_do, daemon=True)
            t.start()
            t.join(timeout=_HARD_TIMEOUT)
            if t.is_alive():
                raise _ProviderError(f"Hard timeout ({_HARD_TIMEOUT}s) — server too slow")
            return _box[0]

        def _classify_result(raw):
            """Turn raw result (bytes|Exception|None) into the right exception or return bytes."""
            if isinstance(raw, urllib.error.HTTPError):
                error_body = raw.read().decode() if hasattr(raw, 'read') else str(raw)
                code = raw.code
                if code == 429 or 'RESOURCE_EXHAUSTED' in error_body:
                    raise _QuotaError(f"Rate limited ({code})")
                elif code in (401, 403):
                    raise _ProviderError(f"Auth error ({code}): {error_body[:100]}")
                elif code == 404 or 'not_found' in error_body.lower():
                    raise _ModelNotFoundError(f"Model not found ({code})")
                elif code == 410:
                    raise _ModelNotFoundError(f"Model deprecated ({code})")
                elif code in (502, 503):
                    raise _ProviderError(f"Service unavailable ({code})")
                else:
                    raise _ProviderError(f"HTTP {code}: {error_body[:200]}")
            elif isinstance(raw, urllib.error.URLError):
                raise _ProviderError(f"Connection/timeout: {raw}")
            elif isinstance(raw, Exception):
                raise _ProviderError(f"Connection error: {raw}")
            elif raw is None:
                raise _ProviderError("No response received")
            return raw  # bytes — success

        # ─── Attempt 1: DIRECT connection + randomized fingerprint ───
        _randomize_fingerprint(req)
        _raw = _fire_request(req)
        try:
            _raw = _classify_result(_raw)
        except _QuotaError:
            # 429 on direct → activate PHANTOM EVASION: retry with proxy + new fingerprint
            for _px_attempt in range(_PROXY_RETRIES):
                proxy_addr = _phantom_pool.get_proxy()
                if not proxy_addr:
                    break  # no proxies available — propagate 429

                # Clone request with fresh fingerprint for proxy attempt
                proxy_req = urllib.request.Request(
                    req.full_url, data=req.data, method=req.get_method()
                )
                for hk, hv in req.header_items():
                    if hk.lower() not in ('host',):
                        proxy_req.add_unredirected_header(hk, hv)
                _randomize_fingerprint(proxy_req)  # NEW fingerprint each proxy try

                print(f"  👻 Phantom evasion #{_px_attempt+1}: proxy → {proxy_addr[:20]}…", end='', flush=True)
                try:
                    _px_raw = _fire_request(proxy_req, proxy_addr=proxy_addr)
                    _raw = _classify_result(_px_raw)
                    _phantom_pool.report_success(proxy_addr)
                    print(f" ✓")
                    break  # success!
                except _QuotaError:
                    _phantom_pool.report_failure(proxy_addr)
                    print(f" → 429")
                    continue
                except (_ProviderError, Exception) as px_err:
                    _phantom_pool.report_failure(proxy_addr)
                    print(f" → fail")
                    continue
            else:
                # All proxy retries exhausted — propagate original 429
                raise _QuotaError("Rate limited (429) — phantom evasion exhausted")

        try:
            result = json.loads(_raw.decode())
        except Exception as e:
            raise _ProviderError(f"JSON decode error: {e} — raw: {_raw[:200]}")

        # Extract text from response
        try:
            text = result['choices'][0]['message']['content']
        except (KeyError, IndexError):
            raise _ProviderError(f"Unexpected response format: {json.dumps(result)[:200]}")

        # Parse JSON from text
        text = text.strip()

        # Strip <think>...</think> blocks from thinking models (qwen3-vl etc)
        import re
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()

        # Strip markdown code fences if present
        if text.startswith('```'):
            # Remove first line (```json or ```)
            text = text.split('\n', 1)[1] if '\n' in text else text[3:]
            if text.endswith('```'):
                text = text[:-3]
            text = text.strip()

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as e:
            # Try to find JSON within the text
            json_start = text.find('{')
            json_end = text.rfind('}')
            if json_start >= 0 and json_end > json_start:
                try:
                    parsed = json.loads(text[json_start:json_end + 1])
                except json.JSONDecodeError:
                    raise _JsonParseError(f"Cannot parse JSON: {e}")
            else:
                raise _JsonParseError(f"No JSON found in response: {text[:200]}")

        print(f"  ✓ Analysis received ({len(text)} chars)")

        # Save raw JSON for debugging
        debug_path = 'output/final/provider_analysis.json'
        os.makedirs(os.path.dirname(debug_path), exist_ok=True)
        with open(debug_path, 'w', encoding='utf-8') as f:
            json.dump(parsed, f, ensure_ascii=False, indent=2)
        print(f"  💾 Saved analysis → provider_analysis.json")

        return parsed

    def _parse_manifest(self, raw: dict) -> GeminiManifest:
        """Parse raw JSON into structured GeminiManifest (same format)."""
        manifest = GeminiManifest(raw_json=raw)

        # Metadata
        meta = raw.get('metadata', {})
        manifest.language = meta.get('language', 'tr')
        manifest.virality_score = meta.get('estimated_virality_score', 0)
        manifest.music_mood = meta.get('background_music_mood', 'Dramatic')

        offset = self._clip_offset

        # Timeline segments
        for seg_data in raw.get('edit_timeline', []):
            seg = GeminiSegment(
                segment_id=seg_data.get('segment_id', 0),
                start=float(seg_data.get('start_time_sec', 0)) + offset,
                end=float(seg_data.get('end_time_sec', 0)) + offset,
                is_hook=bool(seg_data.get('is_hook', False)),
                crop_x=float(seg_data.get('crop_center_x', 0.5)),
                crop_y=float(seg_data.get('crop_center_y', 0.5)),
                zoom=float(seg_data.get('zoom_level', 1.0)),
            )

            audio_data = seg_data.get('audio', {})
            seg.speaker = audio_data.get('speaker_label', 'Unknown')
            seg.transcript = audio_data.get('transcript', '')
            seg.emoji = audio_data.get('sentiment_emoji', '')
            seg.volume_boost = float(audio_data.get('volume_boost', 1.0))

            overlay = seg_data.get('overlay_text', {})
            seg.subtitle_color = overlay.get('color_hex', '#FFFFFF')
            seg.subtitle_animation = overlay.get('animation', 'pop_in')

            manifest.segments.append(seg)

            if seg.is_hook and manifest.hook_segment is None:
                manifest.hook_segment = seg

        # Emoji directives (new format: x_percent, y_percent, size_px)
        for emo_data in raw.get('emoji_overlays', []):
            manifest.emoji_directives.append(GeminiEmojiDirective(
                emoji=emo_data.get('emoji', '🔥'),
                timestamp=float(emo_data.get('timestamp', 0)) + offset,
                duration=float(emo_data.get('duration', 2.0)),
                x_percent=float(emo_data.get('x_percent', 0.75)),
                y_percent=float(emo_data.get('y_percent', 0.15)),
                size_px=int(emo_data.get('size_px', 150)),
                position=emo_data.get('position', 'top_right'),
                size=emo_data.get('size', 'large'),
            ))

        # Visual effects
        for vfx_data in raw.get('visual_effects', []):
            manifest.visual_effects.append(VisualEffect(
                effect_type=vfx_data.get('type', 'zoom_in'),
                start=float(vfx_data.get('start_time_sec', 0)) + offset,
                end=float(vfx_data.get('end_time_sec', 0)) + offset,
                params=vfx_data.get('params', {}),
            ))

        # Blur regions
        for blur_data in raw.get('blur_regions', []):
            manifest.blur_regions.append(GeminiBlurRegion(
                start=float(blur_data.get('timestamp_start', 0)) + offset,
                end=float(blur_data.get('timestamp_end', 0)) + offset,
                box=blur_data.get('box_normalized', [0, 0, 0, 0]),
                reason=blur_data.get('reason', ''),
            ))

        # Ensure at least one hook
        if not manifest.hook_segment and manifest.segments:
            manifest.segments[0].is_hook = True
            manifest.hook_segment = manifest.segments[0]

        # Narration script
        narration = raw.get('narration_script', {})
        manifest.narration_full_text = narration.get('full_text', '')
        for line_data in narration.get('lines', []):
            manifest.narration_lines.append(NarrationLine(
                text=line_data.get('text', ''),
                start=float(line_data.get('start_time_sec', 0)) + offset,
                end=float(line_data.get('end_time_sec', 0)) + offset,
                emotion=line_data.get('emotion', 'neutral'),
            ))

        # ── CTA DEDUP: Remove duplicate "abone" / subscribe lines ──
        # Keep only the LAST CTA line if multiple exist
        if len(manifest.narration_lines) >= 2:
            cta_keywords = ['abone', 'beğen', 'takip', 'subscribe']
            cta_indices = []
            for i, nl in enumerate(manifest.narration_lines):
                text_lower = nl.text.lower()
                if any(kw in text_lower for kw in cta_keywords):
                    cta_indices.append(i)
            # If more than one CTA line found, keep only the last one
            if len(cta_indices) > 1:
                to_remove = cta_indices[:-1]  # remove all but last
                manifest.narration_lines = [
                    nl for i, nl in enumerate(manifest.narration_lines)
                    if i not in to_remove
                ]
                print(f"  🔄 Removed {len(to_remove)} duplicate CTA line(s)")
                # Update full text
                manifest.narration_full_text = ' '.join(
                    nl.text for nl in manifest.narration_lines
                )

        # Save narration for debugging
        if manifest.narration_full_text:
            script_path = 'output/final/narration_script.txt'
            os.makedirs(os.path.dirname(script_path), exist_ok=True)
            with open(script_path, 'w', encoding='utf-8') as f:
                f.write(manifest.narration_full_text)
                f.write('\n\n--- LINES ---\n')
                for nl in manifest.narration_lines:
                    f.write(f"[{nl.start:.1f}s-{nl.end:.1f}s] ({nl.emotion}) {nl.text}\n")
            print(f"  📝 Narration script saved → narration_script.txt")

        # ─── NEW v18 FIELDS ───────────────────────────────────────
        manifest.cinematography_style = raw.get('cinematography_style', 'smooth_cinematic')
        manifest.color_grade_target = raw.get('color_grade_target', 'none')

        he_data = raw.get('hook_engineering', {})
        if he_data:
            manifest.hook_engineering = HookEngineering(
                hook_text=he_data.get('hook_text', ''),
                hook_font_style=he_data.get('hook_font_style', 'impact_red'),
                hook_position=he_data.get('hook_position', 'top_center'),
            )

        for ec_data in raw.get('emoji_choreography', []):
            manifest.emoji_choreography.append(EmojiChoreography(
                emoji=ec_data.get('emoji', '🔥'),
                timestamp=float(ec_data.get('timestamp', 0)) + offset,
                duration=float(ec_data.get('duration', 2.0)),
                x_percent=float(ec_data.get('x_percent', 0.75)),
                y_percent=float(ec_data.get('y_percent', 0.15)),
                size_px=int(ec_data.get('size_px', 150)),
                entry_animation=ec_data.get('entry_animation', 'bounce_in'),
                exit_animation=ec_data.get('exit_animation', 'fade_out'),
                motion_path=ec_data.get('motion_path', 'static'),
                scale_pulse=bool(ec_data.get('scale_pulse', False)),
                layer_depth=int(ec_data.get('layer_depth', 1)),
                trigger=ec_data.get('trigger', 'keyword'),
            ))

        for sfx_adv in raw.get('sfx_advanced', []):
            manifest.sfx_advanced.append(SfxAdvanced(
                type=sfx_adv.get('type', 'pop'),
                timestamp=float(sfx_adv.get('timestamp', 0)) + offset,
                volume=float(sfx_adv.get('volume', 0.25)),
                pitch_shift_semitones=int(sfx_adv.get('pitch_shift_semitones', 0)),
                pan_lr=float(sfx_adv.get('pan_lr', 0.0)),
            ))

        amr_data = raw.get('audio_mix_recommendation', {})
        if amr_data:
            manifest.audio_mix_recommendation = AudioMixRecommendation(
                narration_db=float(amr_data.get('narration_db', -6)),
                original_audio_db=float(amr_data.get('original_audio_db', -18)),
                music_db=float(amr_data.get('music_db', -14)),
                sfx_db=float(amr_data.get('sfx_db', -14)),
                eq_preset=amr_data.get('eq_preset', 'voice_clarity'),
            )

        for tom_data in raw.get('text_overlay_moments', []):
            manifest.text_overlay_moments.append(TextOverlayMoment(
                text=tom_data.get('text', ''),
                start=float(tom_data.get('start_time_sec', 0)) + offset,
                end=float(tom_data.get('end_time_sec', 0)) + offset,
                position=tom_data.get('position', 'top_center'),
                font_style=tom_data.get('font_style', 'impact_red'),
                animation=tom_data.get('animation', 'kinetic_pop'),
            ))

        nlc_data = raw.get('narrative_language_check', {})
        if nlc_data:
            manifest.narrative_language_check = NarrativeLanguageCheck(
                contains_emoji_in_text=bool(nlc_data.get('contains_emoji_in_text', False)),
                contains_special_chars=bool(nlc_data.get('contains_special_chars', False)),
                all_numbers_written_out=bool(nlc_data.get('all_numbers_written_out', True)),
                no_abbreviations=bool(nlc_data.get('no_abbreviations', True)),
                cta_line_present=bool(nlc_data.get('cta_line_present', True)),
            )

        mf_data = raw.get('monetization_flags', {})
        if mf_data:
            manifest.monetization_flags = MonetizationFlags(
                has_violence=bool(mf_data.get('has_violence', False)),
                has_profanity=bool(mf_data.get('has_profanity', False)),
                has_sexual_content=bool(mf_data.get('has_sexual_content', False)),
                has_copyright_music=bool(mf_data.get('has_copyright_music', False)),
                has_misleading_thumbnail_potential=bool(mf_data.get('has_misleading_thumbnail_potential', False)),
                safe_for_all_advertisers=bool(mf_data.get('safe_for_all_advertisers', True)),
            )

        fer_data = raw.get('fingerprint_evasion_recommendation', {})
        if fer_data:
            manifest.fingerprint_evasion_recommendation = FingerprintEvasionRecommendation(
                apply_crop_nudge=bool(fer_data.get('apply_crop_nudge', True)),
                apply_pitch_shift=bool(fer_data.get('apply_pitch_shift', True)),
                apply_brightness_nudge=bool(fer_data.get('apply_brightness_nudge', True)),
                apply_speed_variation=bool(fer_data.get('apply_speed_variation', True)),
                notes=fer_data.get('notes', ''),
            )

        # YouTube SEO
        yt_data = raw.get('youtube_seo', {})
        if yt_data:
            manifest.youtube_title = yt_data.get('title', '')
            manifest.youtube_description = yt_data.get('description', '')
            manifest.youtube_tags = yt_data.get('tags', [])
            manifest.youtube_hashtags = yt_data.get('hashtags', [])

        return manifest


# ═══════════════════════════════════════════════════════════════════
#  INTERNAL ERROR TYPES
# ═══════════════════════════════════════════════════════════════════

class _ProviderError(Exception):
    """Generic provider error — try next model."""
    pass

class _QuotaError(_ProviderError):
    """429 / rate-limit / quota exhausted."""
    pass

class _ModelNotFoundError(_ProviderError):
    """404 — model doesn't exist on this provider."""
    pass

class _JsonParseError(_ProviderError):
    """Response wasn't valid JSON."""
    pass


# ═══════════════════════════════════════════════════════════════════
#  API KEY MANAGEMENT HELPERS
# ═══════════════════════════════════════════════════════════════════

# Full provider name → config mapping (all vision providers)
_PROVIDER_MAP = {
    "openrouter": OPENROUTER_CONFIG,
    "sambanova": SAMBANOVA_CONFIG,
    "groq": GROQ_CONFIG,
    "together": TOGETHER_CONFIG,
    "hyperbolic": HYPERBOLIC_CONFIG,
    "fireworks": FIREWORKS_CONFIG,
    "cerebras": CEREBRAS_CONFIG,
    "huggingface": HUGGINGFACE_CONFIG,
    "siliconflow": SILICONFLOW_CONFIG,
}


def add_provider_key(provider_name: str, api_key: str):
    """
    Add an API key to a provider at runtime.
    Supports: openrouter, sambanova, groq, huggingface, siliconflow
    """
    name = provider_name.lower().strip()
    if name in _PROVIDER_MAP:
        cfg = _PROVIDER_MAP[name]
        if api_key not in cfg.api_keys:
            cfg.api_keys.append(api_key)
            print(f"  ✓ Added key to {cfg.name} ({len(cfg.api_keys)} keys total)")
    else:
        print(f"  ⚠️  Unknown provider: {provider_name}")
        print(f"  Available: {', '.join(_PROVIDER_MAP.keys())}")


def load_provider_keys_from_env():
    """
    Load API keys from environment variables.
    """
    env_map = {
        "OPENROUTER_API_KEY": OPENROUTER_CONFIG,
        "SAMBANOVA_API_KEY": SAMBANOVA_CONFIG,
        "GROQ_API_KEY": GROQ_CONFIG,
        "TOGETHER_API_KEY": TOGETHER_CONFIG,
        "HYPERBOLIC_API_KEY": HYPERBOLIC_CONFIG,
        "FIREWORKS_API_KEY": FIREWORKS_CONFIG,
        "CEREBRAS_API_KEY": CEREBRAS_CONFIG,
        "HUGGINGFACE_API_KEY": HUGGINGFACE_CONFIG,
        "SILICONFLOW_API_KEY": SILICONFLOW_CONFIG,
    }
    loaded = 0
    for env_var, config in env_map.items():
        key = os.environ.get(env_var, "").strip()
        if key and key not in config.api_keys:
            config.api_keys.append(key)
            loaded += 1
    return loaded


def load_provider_keys_from_json(path: str = "api/secrets.json"):
    """
    Load API keys from a JSON file.
    Supports: openrouter, sambanova, groq, huggingface, siliconflow + GEMINI_API_KEYS
    """
    if not os.path.isfile(path):
        return 0

    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError):
        return 0

    loaded = 0
    for name, config in _PROVIDER_MAP.items():
        keys = data.get(name, [])
        if isinstance(keys, str):
            keys = [keys]
        for key in keys:
            key = key.strip()
            if key and key not in config.api_keys:
                config.api_keys.append(key)
                loaded += 1

    # Also load GEMINI_API_KEYS from secrets.json into the shared constant
    gemini_keys_json = data.get("GEMINI_API_KEYS", [])
    if isinstance(gemini_keys_json, str):
        gemini_keys_json = [gemini_keys_json]
    for gk in gemini_keys_json:
        gk = gk.strip()
        if gk and gk not in GEMINI_API_KEYS:
            GEMINI_API_KEYS.append(gk)
            loaded += 1

    return loaded
