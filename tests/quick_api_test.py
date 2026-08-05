# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Quick API Health Check — All Video Analysis Providers

Tests all AI providers with minimal payload to rank by availability.
Working providers → top of list, Broken → bottom.
"""

import json
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

# Load API keys
with open("api/secrets.json", "r", encoding="utf-8") as f:
    secrets = json.load(f)

OPENROUTER_KEYS = secrets.get("openrouter", [])
SAMBANOVA_KEYS = secrets.get("sambanova", [])
GEMINI_KEYS = secrets.get("GEMINI_API_KEYS", [])

# ═══════════════════════════════════════════════════════════════════
#  TEST CONFIGURATIONS
# ═══════════════════════════════════════════════════════════════════

OPENROUTER_MODELS = [
    "google/gemma-3-27b-it:free",
    "google/gemma-3-4b-it:free",
    "google/gemma-3-12b-it:free",
    "nvidia/nemotron-nano-12b-v2-vl:free",
    "qwen/qwen3-4b:free",
    "meta-llama/llama-4-scout:free",
]

SAMBANOVA_MODELS = [
    "Llama-4-Maverick-17B-128E-Instruct",
]

# Simple test message
TEST_MESSAGE = "Say 'OK' in one word."


def test_openrouter(api_key: str, model: str) -> dict:
    """Test OpenRouter model with simple text query."""
    url = "https://openrouter.ai/api/v1/chat/completions"
    
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": TEST_MESSAGE}],
        "max_tokens": 10,
        "temperature": 0.1,
    }).encode("utf-8")
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "https://github.com/viral-editor",
        "X-Title": "ViralAutoEditor",
    }
    
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            elapsed = time.time() - start
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            return {
                "provider": f"OpenRouter/{model.split('/')[1].split(':')[0]}",
                "status": "✅ OK",
                "time": f"{elapsed:.1f}s",
                "response": content[:30],
                "key_idx": OPENROUTER_KEYS.index(api_key) + 1,
                "sort_key": elapsed,  # For sorting
            }
    except urllib.error.HTTPError as e:
        elapsed = time.time() - start
        error_body = e.read().decode("utf-8", errors="ignore")[:100] if e.fp else ""
        return {
            "provider": f"OpenRouter/{model.split('/')[1].split(':')[0]}",
            "status": f"❌ {e.code}",
            "time": f"{elapsed:.1f}s",
            "response": error_body[:30],
            "key_idx": OPENROUTER_KEYS.index(api_key) + 1,
            "sort_key": 9999,
        }
    except Exception as e:
        elapsed = time.time() - start
        return {
            "provider": f"OpenRouter/{model.split('/')[1].split(':')[0]}",
            "status": f"❌ {type(e).__name__}",
            "time": f"{elapsed:.1f}s",
            "response": str(e)[:30],
            "key_idx": OPENROUTER_KEYS.index(api_key) + 1,
            "sort_key": 9999,
        }


def test_sambanova(api_key: str, model: str) -> dict:
    """Test Sambanova model with simple text query."""
    url = "https://api.sambanova.ai/v1/chat/completions"
    
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": TEST_MESSAGE}],
        "max_tokens": 10,
        "temperature": 0.1,
    }).encode("utf-8")
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            elapsed = time.time() - start
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            return {
                "provider": f"Sambanova/{model.split('-')[0]}-{model.split('-')[1]}",
                "status": "✅ OK",
                "time": f"{elapsed:.1f}s",
                "response": content[:30],
                "key_idx": SAMBANOVA_KEYS.index(api_key) + 1,
                "sort_key": elapsed,
            }
    except urllib.error.HTTPError as e:
        elapsed = time.time() - start
        return {
            "provider": f"Sambanova/{model.split('-')[0]}-{model.split('-')[1]}",
            "status": f"❌ {e.code}",
            "time": f"{elapsed:.1f}s",
            "response": "",
            "key_idx": SAMBANOVA_KEYS.index(api_key) + 1,
            "sort_key": 9999,
        }
    except Exception as e:
        elapsed = time.time() - start
        return {
            "provider": f"Sambanova/{model.split('-')[0]}-{model.split('-')[1]}",
            "status": f"❌ {type(e).__name__}",
            "time": f"{elapsed:.1f}s",
            "response": str(e)[:30],
            "key_idx": SAMBANOVA_KEYS.index(api_key) + 1,
            "sort_key": 9999,
        }


def test_gemini(api_key: str) -> dict:
    """Test Gemini API with simple text query."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
    
    payload = json.dumps({
        "contents": [{"parts": [{"text": TEST_MESSAGE}]}],
        "generationConfig": {"maxOutputTokens": 10, "temperature": 0.1}
    }).encode("utf-8")
    
    headers = {"Content-Type": "application/json"}
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            elapsed = time.time() - start
            content = data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
            return {
                "provider": "Gemini/2.0-flash",
                "status": "✅ OK",
                "time": f"{elapsed:.1f}s",
                "response": content[:30],
                "key_idx": GEMINI_KEYS.index(api_key) + 1,
                "sort_key": elapsed,
            }
    except urllib.error.HTTPError as e:
        elapsed = time.time() - start
        error_body = e.read().decode("utf-8", errors="ignore")[:100] if e.fp else ""
        status = "❌ 429 RateLimit" if e.code == 429 else f"❌ {e.code}"
        return {
            "provider": "Gemini/2.0-flash",
            "status": status,
            "time": f"{elapsed:.1f}s",
            "response": error_body[:30],
            "key_idx": GEMINI_KEYS.index(api_key) + 1,
            "sort_key": 9999 if e.code == 429 else 9998,
        }
    except Exception as e:
        elapsed = time.time() - start
        return {
            "provider": "Gemini/2.0-flash",
            "status": f"❌ {type(e).__name__}",
            "time": f"{elapsed:.1f}s",
            "response": str(e)[:30],
            "key_idx": GEMINI_KEYS.index(api_key) + 1,
            "sort_key": 9999,
        }


def main():
    print("\n" + "═" * 60)
    print("  🔍 VIDEO ANALİZ API HEALTH CHECK")
    print("═" * 60 + "\n")
    
    results = []
    
    # ── Test OpenRouter Models (ALL 7 keys × ALL models) ──
    print(f"Testing OpenRouter ({len(OPENROUTER_KEYS)} keys × {len(OPENROUTER_MODELS)} models)...", end=" ", flush=True)
    or_futures = []
    with ThreadPoolExecutor(max_workers=20) as executor:
        for model in OPENROUTER_MODELS:
            for key in OPENROUTER_KEYS:  # ALL 7 keys
                or_futures.append(executor.submit(test_openrouter, key, model))
        
        for future in as_completed(or_futures):
            results.append(future.result())
    print(f"✓ ({len(or_futures)} tests)")
    
    # ── Test Sambanova ──
    print("Testing Sambanova...", end=" ", flush=True)
    for model in SAMBANOVA_MODELS:
        for key in SAMBANOVA_KEYS:
            results.append(test_sambanova(key, model))
    print(f"✓ ({len(SAMBANOVA_MODELS)} models)")
    
    # ── Test Gemini (all 8 keys) ──
    print("Testing Gemini...", end=" ", flush=True)
    gem_futures = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        for key in GEMINI_KEYS:
            gem_futures.append(executor.submit(test_gemini, key))
        
        for future in as_completed(gem_futures):
            results.append(future.result())
    print(f"✓ ({len(GEMINI_KEYS)} keys)")
    
    # ── Sort: Working first (by speed), Broken last ──
    results.sort(key=lambda x: x["sort_key"])
    
    # ── Display Results ──
    print("\n" + "─" * 60)
    print(f"  {'Provider':<35} {'Status':<15} {'Time':<8} Key")
    print("─" * 60)
    
    working = []
    broken = []
    
    for r in results:
        status_icon = "✅" if "OK" in r["status"] else "❌"
        line = f"  {r['provider']:<35} {r['status']:<15} {r['time']:<8} #{r['key_idx']}"
        print(line)
        
        if "OK" in r["status"]:
            working.append(r)
        else:
            broken.append(r)
    
    # ── Summary ──
    print("\n" + "═" * 60)
    print(f"  📊 ÖZET: {len(working)} Çalışıyor / {len(broken)} Bozuk")
    print("═" * 60)
    
    if working:
        print("\n  🟢 ÇALIŞAN PROVIDER'LAR (hız sırasına göre):")
        seen = set()
        for r in working:
            key = r['provider']
            if key not in seen:
                seen.add(key)
                print(f"     • {r['provider']} ({r['time']})")
    
    if broken:
        print("\n  🔴 BOZUK/RATE LIMITED:")
        seen = set()
        for r in broken:
            key = f"{r['provider']}_{r['status']}"
            if key not in seen:
                seen.add(key)
                print(f"     • {r['provider']}: {r['status']}")
    
    print("\n")
    
    # Return working count for automation
    return len(working)


if __name__ == "__main__":
    main()
