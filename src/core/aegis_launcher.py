#!/usr/bin/env python3
# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
╔══════════════════════════════════════════════════════════════════════╗
║    AEGIS PROTOCOL — AUTONOMOUS VIRAL VIDEO EDITOR LAUNCHER         ║
║    Full-Stack Pre-Flight + Self-Healing + Smart Provider Routing    ║
╚══════════════════════════════════════════════════════════════════════╝

Masaüstü kısayolundan tek tıkla çalışır:
  1. Tüm API'ları paralel test eder (OpenRouter 42 model, Gemini 8 key,
     Sambanova, ElevenLabs kredi, Azure TTS)
  2. Hız sıralaması yapar, en hızlıları öncelikli kullanır
  3. Provider stratejisini multi_provider_analyzer'a yazar
  4. ham videolar/ klasöründeki tüm videoları sırasıyla editler
  5. Hata olursa otonom çözer — ASLA durmaz

Zero-sleep, zero-silentcontinue, ultra-short timeouts.
"""

import os, sys, json, time, threading, urllib.request, urllib.error
import ssl, random, re, traceback, shutil, subprocess
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Tuple, Optional

# ═══════════════════════════════════════════════════════════════
#  PATHS
# ═══════════════════════════════════════════════════════════════
from pathlib import Path
WORKSPACE = str(Path(__file__).resolve().parent.parent.parent)


def _read_env_file(path: Path) -> Dict[str, str]:
    data: Dict[str, str] = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


_PROJECT_ENV = _read_env_file(Path(WORKSPACE) / ".env")
_VAULT_ENV = _read_env_file(Path(WORKSPACE).parent / "SECURE_VAULT_DO_NOT_PUSH.env")


def _env_value(name: str, default: str) -> str:
    return os.getenv(name) or _PROJECT_ENV.get(name) or _VAULT_ENV.get(name) or default


_FALLBACK_OUTPUT_DIR = r"C:\Users\CAN ERGÜL\OneDrive\Masaüstü\erg studio"

SECRETS     = os.path.join(WORKSPACE, "api", "secrets.json")
HAM_DIR     = os.path.join(WORKSPACE, "ham videolar")
OUTPUT_DIR  = _env_value("DESKTOP_STUDIO_PATH", _FALLBACK_OUTPUT_DIR)
LOG_DIR     = os.path.join(WORKSPACE, "batch_logs")
DONE_FILE   = os.path.join(LOG_DIR, "completed.json")
MPA_PATH    = os.path.join(WORKSPACE, "viral_editor", "multi_provider_analyzer.py")
VIDEO_EXTS  = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ═══════════════════════════════════════════════════════════════
#  ANSI COLORS (cmd.exe ANSI support)
# ═══════════════════════════════════════════════════════════════
os.system("")  # Enable ANSI on Windows cmd
G  = "\033[92m"   # Green
R  = "\033[91m"   # Red
Y  = "\033[93m"   # Yellow
C  = "\033[96m"   # Cyan
B  = "\033[94m"   # Blue
M  = "\033[95m"   # Magenta
W  = "\033[97m"   # White
D  = "\033[90m"   # Dark/Gray
BOLD = "\033[1m"
RST = "\033[0m"

def banner():
    print(f"""{C}{BOLD}
    ╔══════════════════════════════════════════════════════╗
    ║   ⚡ AEGIS PROTOCOL — AUTONOMOUS VIDEO EDITOR ⚡    ║
    ║        Full-Auto • Self-Healing • Zero-Stop         ║
    ╚══════════════════════════════════════════════════════╝{RST}
    """)

# ═══════════════════════════════════════════════════════════════
#  LOAD SECRETS
# ═══════════════════════════════════════════════════════════════
def load_secrets() -> dict:
    with open(SECRETS, "r", encoding="utf-8") as f:
        return json.load(f)

# ═══════════════════════════════════════════════════════════════
#  PHASE 1: PARALLEL API HEALTH CHECK + SPEED BENCHMARK
# ═══════════════════════════════════════════════════════════════

class ProviderResult:
    """Single test result."""
    def __init__(self, provider: str, key_idx: int, model: str,
                 status: str, latency: float, detail: str = ""):
        self.provider = provider
        self.key_idx = key_idx
        self.model = model
        self.status = status   # "ok", "429", "500", "timeout", "error"
        self.latency = latency
        self.detail = detail

    @property
    def ok(self): return self.status == "ok"


def _test_openrouter_key(key: str, key_idx: int, model: str,
                          results: list, lock: threading.Lock):
    """Test one OpenRouter key × model combo with vision frame."""
    try:
        url = "https://openrouter.ai/api/v1/chat/completions"
        payload = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": "Reply OK"}],
            "max_tokens": 3,
        }).encode()
        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {key}")
        req.add_header("HTTP-Referer", "https://github.com/aegis-protocol")
        req.add_header("X-Title", "AegisProtocol")
        # Fingerprint randomization
        _add_fingerprint(req)
        t0 = time.time()
        resp = urllib.request.urlopen(req, timeout=6)
        data = json.loads(resp.read())
        txt = data["choices"][0]["message"]["content"][:8]
        lat = time.time() - t0
        with lock:
            results.append(ProviderResult("openrouter", key_idx, model, "ok", lat, txt))
    except urllib.error.HTTPError as e:
        lat = time.time() - t0 if 't0' in dir() else 99
        code = e.code
        st = "429" if code == 429 else f"http{code}"
        with lock:
            results.append(ProviderResult("openrouter", key_idx, model, st, lat))
    except Exception as e:
        with lock:
            results.append(ProviderResult("openrouter", key_idx, model, "error", 99, str(e)[:30]))


def _test_gemini_key(key: str, key_idx: int, results: list, lock: threading.Lock):
    """Test one Gemini key."""
    t0 = time.time()
    try:
        url = (f"https://generativelanguage.googleapis.com/v1beta/"
               f"models/gemini-2.0-flash:generateContent?key={key}")
        payload = json.dumps({"contents": [{"parts": [{"text": "Say OK"}]}]}).encode()
        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Content-Type", "application/json")
        resp = urllib.request.urlopen(req, timeout=6)
        data = json.loads(resp.read())
        txt = data["candidates"][0]["content"]["parts"][0]["text"][:8]
        lat = time.time() - t0
        with lock:
            results.append(ProviderResult("gemini", key_idx, "gemini-2.0-flash", "ok", lat, txt))
    except urllib.error.HTTPError as e:
        lat = time.time() - t0
        st = "429" if e.code == 429 else f"http{e.code}"
        with lock:
            results.append(ProviderResult("gemini", key_idx, "gemini-2.0-flash", st, lat))
    except Exception as e:
        with lock:
            results.append(ProviderResult("gemini", key_idx, "gemini-2.0-flash", "error", 99, str(e)[:30]))


def _test_sambanova(key: str, results: list, lock: threading.Lock):
    """Test Sambanova."""
    t0 = time.time()
    try:
        url = "https://api.sambanova.ai/v1/chat/completions"
        payload = json.dumps({
            "model": "Llama-4-Maverick-17B-128E-Instruct",
            "messages": [{"role": "user", "content": "Say OK"}],
            "max_tokens": 3,
        }).encode()
        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {key}")
        resp = urllib.request.urlopen(req, timeout=8)
        data = json.loads(resp.read())
        txt = data["choices"][0]["message"]["content"][:8]
        lat = time.time() - t0
        with lock:
            results.append(ProviderResult("sambanova", 1, "llama-4-maverick", "ok", lat, txt))
    except urllib.error.HTTPError as e:
        lat = time.time() - t0
        st = "429" if e.code == 429 else f"http{e.code}"
        with lock:
            results.append(ProviderResult("sambanova", 1, "llama-4-maverick", st, lat))
    except Exception as e:
        with lock:
            results.append(ProviderResult("sambanova", 1, "llama-4-maverick", "error", 99, str(e)[:20]))


def _test_groq_key(key: str, key_idx: int, model: str,
                   results: list, lock: threading.Lock):
    """Test one Groq key with browser headers (bypass Cloudflare)."""
    t0 = time.time()
    try:
        url = "https://api.groq.com/openai/v1/chat/completions"
        payload = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": "Reply OK"}],
            "max_tokens": 3,
            "temperature": 0.0,
        }).encode()
        req = urllib.request.Request(url, data=payload, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {key}")
        # CRITICAL: Browser headers for Cloudflare bypass
        req.add_header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36")
        req.add_header("Origin", "https://console.groq.com")
        req.add_header("Referer", "https://console.groq.com/")
        req.add_header("Sec-Fetch-Mode", "cors")
        
        resp = urllib.request.urlopen(req, timeout=8)
        data = json.loads(resp.read())
        txt = data["choices"][0]["message"]["content"][:8]
        lat = time.time() - t0
        short_model = model.split("/")[-1][:25]
        with lock:
            results.append(ProviderResult("groq", key_idx, short_model, "ok", lat, txt))
    except urllib.error.HTTPError as e:
        lat = time.time() - t0
        code = e.code
        st = "429" if code == 429 else f"http{code}"
        short_model = model.split("/")[-1][:25]
        with lock:
            results.append(ProviderResult("groq", key_idx, short_model, st, lat))
    except Exception as e:
        lat = time.time() - t0
        short_model = model.split("/")[-1][:25]
        with lock:
            results.append(ProviderResult("groq", key_idx, short_model, "error", lat, str(e)[:30]))


def _test_elevenlabs_key(key: str, key_idx: int, results: list, lock: threading.Lock):
    """Check ElevenLabs credit balance."""
    t0 = time.time()
    try:
        import requests
        r = requests.get(
            "https://api.elevenlabs.io/v1/user/subscription",
            headers={"xi-api-key": key},
            timeout=5,
        )
        lat = time.time() - t0
        if r.ok:
            s = r.json()
            used = s.get("character_count", 0)
            limit = s.get("character_limit", 0)
            remaining = limit - used
            tier = s.get("tier", "?")
            with lock:
                results.append(ProviderResult(
                    "elevenlabs", key_idx, tier, "ok", lat,
                    f"{remaining:,}/{limit:,} chars"
                ))
        else:
            with lock:
                results.append(ProviderResult("elevenlabs", key_idx, "?", f"http{r.status_code}", lat))
    except Exception as e:
        with lock:
            results.append(ProviderResult("elevenlabs", key_idx, "?", "error", 99, str(e)[:20]))


def _add_fingerprint(req):
    """Mini fingerprint randomization for API requests."""
    UAS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/130.0.0.0",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/129.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    ]
    LANGS = ["en-US,en;q=0.9", "tr-TR,tr;q=0.9,en;q=0.7", "en-GB,en;q=0.8,tr;q=0.5"]
    req.add_unredirected_header("User-Agent", random.choice(UAS))
    req.add_unredirected_header("Accept-Language", random.choice(LANGS))
    req.add_unredirected_header("DNT", str(random.choice([0, 1])))
    req.add_unredirected_header("Sec-Fetch-Mode", "cors")


def run_preflight(sec: dict) -> dict:
    """
    Run ALL provider tests in parallel. Returns strategy dict.
    Ultra-fast: 6s timeout per test, all run simultaneously.
    """
    print(f"\n{BOLD}{C}{'='*60}")
    print(f"  PHASE 1: API PREFLIGHT — PARALLEL HEALTH CHECK")
    print(f"{'='*60}{RST}\n")

    results: list = []
    lock = threading.Lock()
    threads: list = []

    # ── Load keys ──
    gemini_keys = sec.get("GEMINI_API_KEYS", [])
    if isinstance(gemini_keys, str): gemini_keys = [gemini_keys]
    or_keys = sec.get("openrouter", [])
    if isinstance(or_keys, str): or_keys = [or_keys]
    sb_key = sec.get("sambanova", "")
    if isinstance(sb_key, list): sb_key = sb_key[0] if sb_key else ""
    el_keys = sec.get("elevenlabs", [])
    if isinstance(el_keys, str): el_keys = [el_keys]
    groq_keys = sec.get("groq", [])
    if isinstance(groq_keys, str): groq_keys = [groq_keys]

    # Known good free vision models on OpenRouter
    OR_MODELS = [
        "nvidia/nemotron-nano-12b-v2-vl:free",
        "google/gemma-3-4b-it:free",
        "google/gemma-3-12b-it:free",
        "google/gemma-3-27b-it:free",
        "qwen/qwen-2.5-vl-7b-instruct:free",
        "meta-llama/llama-4-scout:free",
        "meta-llama/llama-4-maverick:free",
        "mistralai/mistral-small-3.1-24b-instruct:free",
        "microsoft/phi-4-multimodal-instruct:free",
        "opengvlab/internvl3-14b:free",
        "google/gemini-2.0-flash-exp:free",
        "moonshotai/moonlight-16b-a3b-instruct:free",
    ]

    # Groq vision models (fastest!)
    GROQ_MODELS = [
        "meta-llama/llama-4-scout-17b-16e-instruct",     # ⚡ 221ms VISION
        "meta-llama/llama-4-maverick-17b-128e-instruct", # 583ms VISION
    ]

    print(f"  {W}Loading keys...{RST}")
    print(f"    Groq:        {len(groq_keys)} keys × {len(GROQ_MODELS)} models  {G}⚡ FASTEST VISION{RST}")
    print(f"    Gemini:      {len(gemini_keys)} keys")
    print(f"    OpenRouter:  {len(or_keys)} keys × {len(OR_MODELS)} models")
    print(f"    Sambanova:   {'1' if sb_key else '0'} key")
    print(f"    ElevenLabs:  {len(el_keys)} keys")
    print()

    t_start = time.time()

    # ── Launch ALL tests in parallel ──
    # Gemini keys
    for i, k in enumerate(gemini_keys, 1):
        t = threading.Thread(target=_test_gemini_key, args=(k, i, results, lock))
        threads.append(t)

    # OpenRouter: first key × all models (to find working models)
    if or_keys:
        for model in OR_MODELS:
            t = threading.Thread(target=_test_openrouter_key,
                               args=(or_keys[0], 1, model, results, lock))
            threads.append(t)
        # Also test remaining keys with one model
        for i, k in enumerate(or_keys[1:], 2):
            t = threading.Thread(target=_test_openrouter_key,
                               args=(k, i, "google/gemma-3-4b-it:free", results, lock))
            threads.append(t)

    # Groq: all keys × all vision models (FASTEST provider!)
    for i, k in enumerate(groq_keys, 1):
        for model in GROQ_MODELS:
            t = threading.Thread(target=_test_groq_key,
                               args=(k, i, model, results, lock))
            threads.append(t)

    # Sambanova
    if sb_key:
        t = threading.Thread(target=_test_sambanova, args=(sb_key, results, lock))
        threads.append(t)

    # ElevenLabs
    for i, k in enumerate(el_keys, 1):
        t = threading.Thread(target=_test_elevenlabs_key, args=(k, i, results, lock))
        threads.append(t)

    print(f"  {Y}⚡ {len(threads)} parallel tests launching...{RST}", flush=True)

    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    elapsed = time.time() - t_start
    print(f"  {G}✓ All tests done in {elapsed:.1f}s{RST}\n")

    # ── Categorize results ──
    gemini_ok    = sorted([r for r in results if r.provider == "gemini" and r.ok],
                          key=lambda r: r.latency)
    gemini_dead  = [r for r in results if r.provider == "gemini" and not r.ok]
    or_ok        = sorted([r for r in results if r.provider == "openrouter" and r.ok],
                          key=lambda r: r.latency)
    or_dead      = [r for r in results if r.provider == "openrouter" and not r.ok]
    groq_ok      = sorted([r for r in results if r.provider == "groq" and r.ok],
                          key=lambda r: r.latency)
    groq_dead    = [r for r in results if r.provider == "groq" and not r.ok]
    sb_ok        = [r for r in results if r.provider == "sambanova" and r.ok]
    sb_dead      = [r for r in results if r.provider == "sambanova" and not r.ok]
    el_ok        = sorted([r for r in results if r.provider == "elevenlabs" and r.ok],
                          key=lambda r: r.latency)
    el_dead      = [r for r in results if r.provider == "elevenlabs" and not r.ok]

    # ── Groq: unique working models and keys ──
    groq_working_models = list(dict.fromkeys(r.model for r in groq_ok))
    groq_working_keys   = list(dict.fromkeys(r.key_idx for r in groq_ok))

    # ── OR: unique working models and keys ──
    or_working_models = list(dict.fromkeys(r.model for r in or_ok))
    or_working_keys   = list(dict.fromkeys(r.key_idx for r in or_ok))

    # ═══════════════════════════════════════════════════
    #  DISPLAY STATUS TABLE
    # ═══════════════════════════════════════════════════
    print(f"{BOLD}{C}{'─'*60}")
    print(f"  KAYNAK DURUM TABLOSU")
    print(f"{'─'*60}{RST}")

    # GROQ (FASTEST - show first!)
    print(f"\n  {BOLD}{G}GROQ{RST} {G}⚡ FASTEST VISION{RST} (Llama-4 Scout 221ms)")
    for r in groq_ok[:6]:
        print(f"    {G}✓{RST} key{r.key_idx}/{r.model}: {r.latency*1000:.0f}ms — {r.detail}")
    for r in groq_dead[:3]:
        print(f"    {R}✗{RST} key{r.key_idx}/{r.model}: {r.status}")
    print(f"    {W}=> {len(groq_working_keys)} key canlı, {len(groq_working_models)} model çalışıyor{RST}")

    # Gemini
    print(f"\n  {BOLD}{M}GEMINI{RST} (video analiz + text)")
    for r in gemini_ok:
        print(f"    {G}✓{RST} key{r.key_idx}: {r.latency*1000:.0f}ms — {r.detail}")
    for r in gemini_dead:
        print(f"    {R}✗{RST} key{r.key_idx}: {r.status}")
    print(f"    {W}=> {len(gemini_ok)}/{len(gemini_ok)+len(gemini_dead)} canlı{RST}")

    # OpenRouter
    print(f"\n  {BOLD}{B}OPENROUTER{RST} (free vision — video analiz)")
    for r in or_ok[:8]:
        short = r.model.split("/")[-1]
        print(f"    {G}✓{RST} key{r.key_idx}/{short}: {r.latency*1000:.0f}ms")
    if len(or_ok) > 8:
        print(f"    {D}... +{len(or_ok)-8} more working{RST}")
    fail_cats = {}
    for r in or_dead:
        fail_cats[r.status] = fail_cats.get(r.status, 0) + 1
    for st, cnt in fail_cats.items():
        print(f"    {R}✗{RST} {cnt}× {st}")
    print(f"    {W}=> {len(or_working_keys)} key canlı, {len(or_working_models)} model çalışıyor{RST}")

    # Sambanova
    print(f"\n  {BOLD}{Y}SAMBANOVA{RST} (free backup)")
    for r in sb_ok:
        print(f"    {G}✓{RST} {r.latency*1000:.0f}ms — {r.detail}")
    for r in sb_dead:
        print(f"    {R}✗{RST} {r.status}")

    # ElevenLabs
    print(f"\n  {BOLD}{M}ELEVENLABS{RST} (TTS)")
    total_chars = 0
    for r in el_ok:
        print(f"    {G}✓{RST} key{r.key_idx} [{r.model}]: {r.detail} ({r.latency*1000:.0f}ms)")
        # Parse remaining chars
        try:
            rem = int(r.detail.split("/")[0].replace(",", "").strip())
            total_chars += rem
        except: pass
    for r in el_dead:
        print(f"    {R}✗{RST} key{r.key_idx}: {r.status}")
    print(f"    {W}=> {len(el_ok)} key canlı, toplam ~{total_chars:,} karakter{RST}")

    # ═══════════════════════════════════════════════════
    #  DETERMINE STRATEGY
    # ═══════════════════════════════════════════════════
    strategy = {
        "gemini_ok": len(gemini_ok),
        "gemini_fastest_idx": gemini_ok[0].key_idx if gemini_ok else None,
        "groq_ok_keys": len(groq_working_keys),
        "groq_ok_models": groq_working_models,
        "or_ok_keys": len(or_working_keys),
        "or_ok_models": or_working_models,
        "sb_ok": len(sb_ok) > 0,
        "el_ok": len(el_ok),
        "el_total_chars": total_chars,
        "or_keys_list": or_keys,
        "groq_keys_list": groq_keys,
        "gemini_keys_list": gemini_keys,
    }

    print(f"\n{BOLD}{C}{'─'*60}")
    print(f"  STRATEJİ")
    print(f"{'─'*60}{RST}")

    # Video Analysis priority: Groq (fastest) → Sambanova → OpenRouter → Gemini
    if groq_working_models and groq_working_keys:
        print(f"  {G}⚡ Video Analiz:{RST} {BOLD}GROQ (221ms){RST} → Sambanova → Gemini (son çare)")
        strategy["video_analysis"] = "groq_first"
    elif sb_ok:
        print(f"  {Y}⚡ Video Analiz:{RST} Sambanova → Gemini (son çare)")
        strategy["video_analysis"] = "sambanova_first"
    elif or_working_models and or_working_keys:
        print(f"  {B}⚡ Video Analiz:{RST} OpenRouter ({len(or_working_models)} model) → Gemini (son çare)")
        strategy["video_analysis"] = "openrouter_first"
    else:
        print(f"  {M}⚡ Video Analiz:{RST} Gemini direkt (tüm providerlar ölü)")
        strategy["video_analysis"] = "gemini_direct"

    if gemini_ok:
        print(f"  {G}⚡ Text/QC:{RST} Gemini ({len(gemini_ok)} key canlı, en hızlı key{gemini_ok[0].key_idx})")
    else:
        print(f"  {R}⚠ Text/QC:{RST} Gemini tümü 429 — QC atlanacak, analiz retry döngüsüyle çözülecek")

    if el_ok:
        print(f"  {G}⚡ TTS:{RST} ElevenLabs ({len(el_ok)} key, {total_chars:,} karakter kaldı)")
    else:
        print(f"  {Y}⚡ TTS:{RST} Azure fallback aktif")

    print()
    return strategy


# ═══════════════════════════════════════════════════════════════
#  PHASE 2: CONFIGURE MULTI_PROVIDER_ANALYZER
# ═══════════════════════════════════════════════════════════════

def configure_providers(strategy: dict):
    """
    Load keys into multi_provider_analyzer, run the REAL health check
    (sorts providers/models by speed), and set _health_checked so
    MultiProviderAnalyzer.__init__ won't re-run it during editing.
    """
    print(f"\n{BOLD}{C}{'='*60}")
    print(f"  PHASE 2: MODEL SPEED TEST — GERÇEK API SIRALAMA")
    print(f"{'='*60}{RST}\n")

    try:
        from src.services.viral_editor.multi_provider_analyzer import (
            load_provider_keys_from_json,
            run_provider_health_check,
            MultiProviderAnalyzer,
            ALL_PROVIDERS,
        )
        # Load all keys into multi_provider_analyzer's global provider configs
        loaded = load_provider_keys_from_json("api/secrets.json")
        print(f"  {G}✓{RST} {loaded} API key yüklendi")

        # REAL health check: parallel test all key×model combos, sort by speed
        run_provider_health_check(timeout=8)

        # ── Mark as done so MultiProviderAnalyzer.__init__ WON'T re-run ──
        MultiProviderAnalyzer._health_checked = True
        MultiProviderAnalyzer._last_health_check = time.time()

        # Show final sorted order
        working = [p.name for p in ALL_PROVIDERS if p.api_keys]
        if working:
            print(f"\n  {G}{BOLD}📊 Kullanım sırası: {' → '.join(working)} → Gemini(fallback){RST}")
            for p in ALL_PROVIDERS:
                if p.api_keys and p.models:
                    top_model = p.models[0].split("/")[-1][:35]
                    print(f"    {G}⚡{RST} {p.name}: en hızlı → {top_model}")
        else:
            print(f"  {Y}⚠ Hiç çalışan provider yok — Gemini direkt kullanılacak{RST}")

    except Exception as e:
        print(f"  {R}⚠ Model speed test hatası: {e}{RST}")
        print(f"  {Y}  Gemini fallback ile devam edilecek{RST}")

    print()


# ═══════════════════════════════════════════════════════════════
#  PHASE 3: AUTONOMOUS VIDEO PROCESSING
# ═══════════════════════════════════════════════════════════════

def find_pending_videos() -> List[str]:
    """Find videos in ham videolar/ not yet in completed.json."""
    if not os.path.isdir(HAM_DIR):
        return []

    all_vids = sorted([
        os.path.join(HAM_DIR, f) for f in os.listdir(HAM_DIR)
        if os.path.splitext(f)[1].lower() in VIDEO_EXTS
    ], key=lambda p: os.path.basename(p))

    # Load completed — only skip successfully edited videos!
    done = {}
    if os.path.exists(DONE_FILE):
        try:
            with open(DONE_FILE, "r", encoding="utf-8") as f:
                done = json.load(f)
        except: pass

    # Only skip videos with status="ok" (successfully edited)
    # Failed videos (status="fail") will be retried
    completed_ok = {name for name, info in done.items() 
                    if isinstance(info, dict) and info.get("status") == "ok"}
    
    pending = [v for v in all_vids if os.path.basename(v) not in completed_ok]
    
    # Show what's skipped
    skipped = [os.path.basename(v) for v in all_vids if os.path.basename(v) in completed_ok]
    if skipped:
        print(f"  {D}ℹ️  {len(skipped)} video daha önce editlenmiş, atlanıyor{RST}")
    
    return pending


def save_done(name: str, status: str, output: str = ""):
    """Mark video as done in completed.json."""
    done = {}
    if os.path.exists(DONE_FILE):
        try:
            with open(DONE_FILE, "r", encoding="utf-8") as f:
                done = json.load(f)
        except: pass
    done[name] = {"status": status, "output": output}
    with open(DONE_FILE, "w", encoding="utf-8") as f:
        json.dump(done, f, ensure_ascii=False, indent=2)


def _is_valid_video(path: str, min_size_kb: int = 500) -> bool:
    """Check if file exists, is a valid video, and has reasonable size."""
    if not path or not os.path.exists(path):
        return False
    size = os.path.getsize(path)
    if size < min_size_kb * 1024:  # Too small = corrupted
        return False
    # Quick ffprobe check
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'json', path],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            duration = float(data.get('format', {}).get('duration', 0))
            return duration > 1.0  # At least 1 second
    except:
        pass
    return False


def _find_existing_output(stem: str) -> Optional[str]:
    """Check if video was already edited (in output/final or erg studio)."""
    # Check output/final
    tmp_path = os.path.join(WORKSPACE, "output", "final", f"{stem}_edited.mp4")
    if _is_valid_video(tmp_path):
        return tmp_path
    
    # Check erg studio for any file starting with stem
    for f in os.listdir(OUTPUT_DIR):
        if f.lower().endswith('.mp4') and stem.lower() in f.lower():
            full = os.path.join(OUTPUT_DIR, f)
            if _is_valid_video(full):
                return full
    return None


def process_single_video(vpath: str, idx: int, total: int) -> Tuple[bool, str, str]:
    """
    Process one video through the full pipeline.
    Returns: (success, output_path, title)
    
    SMART PROTECTION:
    - If output video already exists and is valid → skip (no API waste!)
    - WinError 32 (file locked) → wait and retry copy only, not whole edit
    - API 429 → 60s retry loop (built into auto_editor)
    - TTS fail → Azure fallback (built into elevenlabs_tts)
    """
    vname = os.path.basename(vpath)
    stem = os.path.splitext(vname)[0]
    log_path = os.path.join(LOG_DIR, f"{vname}.log")
    out_tmp = os.path.join(WORKSPACE, "output", "final", f"{stem}_edited.mp4")
    os.makedirs(os.path.dirname(out_tmp), exist_ok=True)

    # ── SMART CHECK: If output already exists and valid, skip! ──
    existing = _find_existing_output(stem)
    if existing:
        size_mb = os.path.getsize(existing) / (1024*1024)
        print(f"\n  {BOLD}{G}[{idx}/{total}]{RST} {W}{vname}{RST} — {G}✓ Zaten editlenmiş!{RST} ({size_mb:.1f}MB)")
        return True, existing, f"{stem}_edited"

    MAX_RETRIES = 3
    
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            print(f"\n  {BOLD}{C}[{idx}/{total}]{RST} {W}{vname}{RST}", end="")
            if attempt > 1:
                print(f" {Y}(retry #{attempt}){RST}", end="")
            print(f" — processing...", flush=True)

            # Redirect stdout to log
            old_stdout = sys.stdout
            log_f = open(log_path, "w", encoding="utf-8")
            
            class LogTee:
                """Write to both log and console summary."""
                def __init__(self, log, real):
                    self._log = log
                    self._real = real
                    self._buf = ""
                def write(self, d):
                    self._log.write(d)
                    self._log.flush()
                    # Show key phases in console
                    self._buf += d
                    while "\n" in self._buf:
                        ln, self._buf = self._buf.split("\n", 1)
                        s = ln.strip()
                        if any(kw in s for kw in [
                            "VIRAL EDIT COMPLETE", "MULTI-PROVIDER", "GEMINI AI",
                            "Line ", "Narration:", "TTS:", "FINAL DELIVERY",
                            "Error", "error", "429", "Retry",
                        ]):
                            self._real.write(f"    {D}{s}{RST}\n")
                            self._real.flush()
                def flush(self): self._log.flush()
                def fileno(self): return self._real.fileno()
            
            sys.stdout = LogTee(log_f, old_stdout)

            try:
                from src.services.viral_editor.auto_editor import ViralAutoEditor, EditPreset
                
                config = EditPreset(
                    crop_mode='center', enable_zoom=True, zoom_max=1.12,
                    color_contrast=1.12, color_saturation=1.18,
                    add_subtitles=True, use_karaoke=True, whisper_model='tiny', language='tr',
                    enable_hook=False, add_emojis=True, emoji_size=64, max_emoji_overlays=6,
                    add_sfx=True, sfx_volume=0.4,
                    use_gemini=True, use_narration=True,
                    tts_provider='elevenlabs', elevenlabs_voice='eric',
                    narration_volume=1.0, original_audio_volume=0.12,
                    music_path=os.path.join(WORKSPACE, "music", "cathedral_of_asphalt.mp3"),
                    music_volume=0.10,
                    watermark_path=os.path.join(WORKSPACE, "watermark", "watermark.png"),
                    output_width=1080, output_height=1920, crf=16, preset='slow',
                    enable_stealth=True, enable_fingerprint_evasion=True,
                    enable_capcut_signature=True,
                    color_grade_preset='cool_restoration_blue',
                    enable_vignette=False, enable_film_grain=False,
                    enable_text_overlays=False, enable_hook_text=False,
                    enable_monetization_check=True,
                    eq_preset='voice_clarity',
                    narration_db=-6.0, original_audio_db=-18.0,
                    music_db=-14.0, sfx_db=-14.0,
                )

                editor = ViralAutoEditor()
                result = editor.process(
                    input_path=vpath,
                    output_path=out_tmp,
                    config=config,
                )

                if result and os.path.exists(result):
                    title = ""
                    if editor.gemini_manifest and editor.gemini_manifest.youtube_title:
                        title = editor.gemini_manifest.youtube_title

                    # Move to erg studio
                    final_name = f"{title}.mp4" if title else f"{stem}_edited.mp4"
                    # Sanitize filename
                    final_name = re.sub(r'[<>:"/\\|?*]', '', final_name)
                    final_path = os.path.join(OUTPUT_DIR, final_name)
                    
                    # ─── SMART FILE COPY: WinError 32 protection ───
                    # If file locked, retry copy only (not whole edit!)
                    copy_success = False
                    for copy_try in range(5):
                        try:
                            if os.path.exists(result):
                                shutil.copy2(result, final_path)
                            copy_success = True
                            break
                        except PermissionError as pe:
                            # WinError 32: file in use by another process
                            if "WinError 32" in str(pe) or "being used" in str(pe):
                                print(f"    {Y}⚠ Dosya kilitli, {3*(copy_try+1)}s bekleniyor...{RST}")
                                time.sleep(3 * (copy_try + 1))  # 3, 6, 9, 12, 15s
                            else:
                                raise
                    
                    if not copy_success:
                        # Last resort: temp file is already the edit, save path
                        if _is_valid_video(result):
                            print(f"    {Y}⚠ Dosya kilidi çözülemedi ama edit TAMAM — {result}{RST}")
                            final_path = result  # Use temp path directly
                        else:
                            raise PermissionError(f"WinError 32 persistent: {result}")

                    sys.stdout = old_stdout
                    log_f.close()

                    size_mb = os.path.getsize(final_path) / (1024*1024) if os.path.exists(final_path) else 0
                    print(f"    {G}✅ TAMAM{RST} — {final_name} ({size_mb:.1f}MB)")
                    return True, final_path, title
                else:
                    raise FileNotFoundError(f"Output missing: {result}")

            finally:
                sys.stdout = old_stdout
                log_f.close()

        except Exception as e:
            err_msg = str(e)
            print(f"    {R}✗ Hata (attempt {attempt}/{MAX_RETRIES}): {err_msg[:80]}{RST}")

            if attempt < MAX_RETRIES:
                # Smart backoff: 429/quota → longer wait, other errors → short
                if "429" in err_msg or "quota" in err_msg.lower():
                    wait = 30
                    print(f"    {Y}⏳ Quota hatası — {wait}s bekleniyor...{RST}", flush=True)
                else:
                    wait = 5
                    print(f"    {Y}⏳ {wait}s sonra retry...{RST}", flush=True)
                
                # Visible countdown (no silent sleep!)
                for sec in range(wait, 0, -5):
                    print(f"      {D}{sec}s...{RST}", flush=True)
                    time.sleep(5)

                # Clean up temp files for retry
                for tmp in [out_tmp]:
                    if os.path.exists(tmp):
                        os.remove(tmp)
            else:
                print(f"    {R}❌ {vname} BAŞARISIZ — 3 deneme tükendi{RST}")
                # Write error log
                err_log = os.path.join(LOG_DIR, f"{vname}.error.log")
                with open(err_log, "w", encoding="utf-8") as f:
                    f.write(f"Video: {vname}\n")
                    f.write(f"Error: {err_msg}\n")
                    f.write(f"Time: {datetime.now()}\n")
                    f.write(f"Traceback:\n{traceback.format_exc()}\n")
                return False, err_msg, ""

    return False, "max retries", ""


# ═══════════════════════════════════════════════════════════════
#  MAIN — FULL AUTONOMOUS PIPELINE
# ═══════════════════════════════════════════════════════════════

def main():
    banner()
    
    print(f"  {W}Tarih: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}{RST}")
    print(f"  {W}Workspace: {WORKSPACE}{RST}")
    print(f"  {W}Output: {OUTPUT_DIR}{RST}")
    
    # ── Validate environment ──
    if not os.path.exists(SECRETS):
        print(f"\n{R}✗ api/secrets.json bulunamadı!{RST}")
        input("Enter'a bas...")
        return

    sec = load_secrets()

    # ── PHASE 1: Preflight ──
    strategy = run_preflight(sec)

    # ── PHASE 2: Configure providers ──
    configure_providers(strategy)

    # ── PHASE 3: Find videos ──
    pending = find_pending_videos()
    
    print(f"\n{BOLD}{C}{'='*60}")
    print(f"  PHASE 3: VIDEO PROCESSING")
    print(f"{'='*60}{RST}")
    
    if not pending:
        print(f"\n  {Y}Bekleyen video yok. ham videolar/ klasörüne video ekle.{RST}")
        input("\nEnter'a bas...")
        return

    print(f"\n  {W}Bekleyen: {len(pending)} video{RST}")
    for i, v in enumerate(pending, 1):
        size = os.path.getsize(v) / (1024*1024)
        print(f"    {D}{i}. {os.path.basename(v)} ({size:.1f}MB){RST}")

    print(f"\n  {Y}⚡ 3 saniye sonra başlıyor...{RST}", flush=True)
    time.sleep(3)

    # ── Process each video ──
    results = []
    batch_start = time.time()

    for idx, vpath in enumerate(pending, 1):
        vname = os.path.basename(vpath)
        v_start = time.time()

        ok, output, title = process_single_video(vpath, idx, len(pending))
        elapsed = time.time() - v_start

        results.append({
            "video": vname,
            "ok": ok,
            "elapsed": elapsed,
            "title": title,
            "output": output,
        })

        # Save progress
        if ok:
            save_done(vname, "ok", output)
        else:
            save_done(vname, "fail", output)

        # Summary line
        if ok:
            print(f"\n  {G}{'─'*50}")
            print(f"  ✅ [{idx}/{len(pending)}] {vname} → {title}")
            print(f"     {elapsed:.0f}s{RST}")
        else:
            print(f"\n  {R}{'─'*50}")
            print(f"  ❌ [{idx}/{len(pending)}] {vname} — FAILED")
            print(f"     {output[:60]}{RST}")

    # ═══════════════════════════════════════════════════
    #  FINAL REPORT
    # ═══════════════════════════════════════════════════
    batch_elapsed = time.time() - batch_start
    ok_count = sum(1 for r in results if r["ok"])
    fail_count = len(results) - ok_count

    print(f"\n\n{BOLD}{C}{'═'*60}")
    print(f"  BATCH COMPLETE — FINAL REPORT")
    print(f"{'═'*60}{RST}")
    print(f"\n  {G}✅ Başarılı: {ok_count}{RST}")
    if fail_count:
        print(f"  {R}❌ Başarısız: {fail_count}{RST}")
    print(f"  {W}⏱  Toplam: {batch_elapsed/60:.1f} dakika{RST}")
    print()

    for r in results:
        icon = f"{G}✅{RST}" if r["ok"] else f"{R}❌{RST}"
        print(f"  {icon} {r['video']}: {r['title'] or r['output'][:40]} ({r['elapsed']:.0f}s)")

    print(f"\n  {W}Output: {OUTPUT_DIR}{RST}")
    print(f"\n{C}{'═'*60}{RST}")
    
    input(f"\n{W}Enter'a bas kapatmak için...{RST}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Y}⚠ Kullanıcı tarafından iptal edildi.{RST}")
    except Exception as e:
        print(f"\n{R}✗ KRİTİK HATA: {e}{RST}")
        traceback.print_exc()
        input(f"\n{W}Enter'a bas...{RST}")
