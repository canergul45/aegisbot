# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
╔══════════════════════════════════════════════════════════════════╗
║  FAST API HEALTH CHECK — Tüm provider'ları 1 saniyelik test    ║
║                                                                  ║
║  OpenRouter: 7 key × 6 model                                   ║
║  Sambanova:  1 key × 1 model                                   ║
║  Gemini:     8 key × 5 model (text-only test)                  ║
║                                                                  ║
║  Çalışanlar sıranın BAŞINA, çalışmayanlar SONUNA alınır.       ║
║  Sonuçlar tools/benchmark_results.json'a kaydedilir.            ║
╚══════════════════════════════════════════════════════════════════╝
"""

import json
import time
import urllib.request
import urllib.error
import ssl
import threading
import os

# ── Load secrets ──────────────────────────────────────────────────
SECRETS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "api", "secrets.json")
with open(SECRETS_PATH, 'r', encoding='utf-8') as f:
    SECRETS = json.load(f)

OPENROUTER_KEYS = SECRETS.get("openrouter", [])
SAMBANOVA_KEYS = SECRETS.get("sambanova", [])
GEMINI_KEYS = SECRETS.get("GEMINI_API_KEYS", [])

# ── Models ────────────────────────────────────────────────────────
OPENROUTER_MODELS = [
    "google/gemma-3-27b-it:free",
    "google/gemma-3-12b-it:free",
    "nvidia/nemotron-nano-12b-v2-vl:free",
    "meta-llama/llama-4-scout:free",
    "qwen/qwen3-4b:free",
    "google/gemma-3-4b-it:free",
]

SAMBANOVA_MODELS = [
    "Llama-4-Maverick-17B-128E-Instruct",
]

GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.5-pro",
    "gemini-2.0-flash-001",
]

# Simple test prompt — text only, no vision (fastest possible)
TEST_PROMPT = "What is 2+2? Reply ONLY the number."


def test_openai_compat(base_url, api_key, model, extra_headers=None, timeout=8):
    """
    Test an OpenAI-compatible endpoint with a minimal text-only request.
    Returns (status, latency_ms, error_msg)
    """
    url = f"{base_url}/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": TEST_PROMPT}],
        "max_tokens": 16,
        "temperature": 0,
    }
    data = json.dumps(payload).encode('utf-8')
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    if extra_headers:
        headers.update(extra_headers)

    req = urllib.request.Request(url, data=data, method='POST')
    for k, v in headers.items():
        req.add_header(k, v)

    t0 = time.time()
    try:
        ctx = ssl.create_default_context()
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        body = resp.read().decode()
        latency = int((time.time() - t0) * 1000)
        
        result = json.loads(body)
        content = result.get('choices', [{}])[0].get('message', {}).get('content', '')
        if content:
            return ('ok', latency, content.strip()[:50])
        return ('empty', latency, 'Empty response')
        
    except urllib.error.HTTPError as e:
        latency = int((time.time() - t0) * 1000)
        code = e.code
        try:
            body = e.read().decode()[:200]
        except:
            body = str(e)
        if code == 429:
            return ('429', latency, f'Rate limited')
        elif code == 401 or code == 403:
            return ('auth_fail', latency, f'{code}: {body[:80]}')
        elif code == 404:
            return ('404', latency, f'Model not found')
        else:
            return ('http_error', latency, f'{code}: {body[:80]}')
    except Exception as e:
        latency = int((time.time() - t0) * 1000)
        return ('error', latency, str(e)[:80])


def test_gemini(api_key, model, timeout=8):
    """
    Test Gemini generateContent with minimal text request.
    Returns (status, latency_ms, error_msg)
    """
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": TEST_PROMPT}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 16}
    }
    data = json.dumps(payload).encode('utf-8')
    
    req = urllib.request.Request(url, data=data, method='POST')
    req.add_header('Content-Type', 'application/json')

    t0 = time.time()
    try:
        ctx = ssl.create_default_context()
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        body = resp.read().decode()
        latency = int((time.time() - t0) * 1000)
        
        result = json.loads(body)
        candidates = result.get('candidates', [])
        if candidates:
            text = candidates[0].get('content', {}).get('parts', [{}])[0].get('text', '')
            return ('ok', latency, text.strip()[:50])
        return ('empty', latency, 'No candidates')
        
    except urllib.error.HTTPError as e:
        latency = int((time.time() - t0) * 1000)
        code = e.code
        try:
            body = e.read().decode()[:200]
        except:
            body = str(e)
        if code == 429 or 'RESOURCE_EXHAUSTED' in body:
            return ('429', latency, 'Rate limited / quota')
        elif code == 404:
            return ('404', latency, 'Model not found')
        else:
            return ('http_error', latency, f'{code}: {body[:80]}')
    except Exception as e:
        latency = int((time.time() - t0) * 1000)
        return ('error', latency, str(e)[:80])


def run_all_tests():
    """Run all API tests in parallel and print results."""
    results = []
    threads = []
    lock = threading.Lock()

    def _add_result(provider, key_idx, model, status, latency, msg):
        with lock:
            results.append({
                'provider': provider,
                'key_idx': key_idx,
                'model': model,
                'status': status,
                'latency_ms': latency,
                'message': msg,
            })

    # ── OpenRouter tests (7 keys × 6 models = 42 tests) ──────────
    # Test key1 with all models to check model availability,
    # Then each key with first model to check key validity
    print("═" * 70)
    print("  🧪 FAST API HEALTH CHECK")
    print("═" * 70)

    # Strategy: test each key with FIRST working model (fast)
    # Then test all models with first working key (model availability)
    
    # Phase 1: All key × model combinations in parallel
    print(f"\n  📡 OpenRouter: {len(OPENROUTER_KEYS)} keys × {len(OPENROUTER_MODELS)} models")
    
    or_extra = {
        "HTTP-Referer": "https://github.com/viral-editor",
        "X-Title": "ViralAutoEditor",
    }
    
    for key_idx, key in enumerate(OPENROUTER_KEYS):
        for model in OPENROUTER_MODELS:
            def _or_test(ki=key_idx, k=key, m=model):
                s, l, msg = test_openai_compat(
                    "https://openrouter.ai/api/v1", k, m, or_extra, timeout=10
                )
                _add_result("OpenRouter", ki+1, m, s, l, msg)
            t = threading.Thread(target=_or_test, daemon=True)
            t.start()
            threads.append(t)

    # ── Sambanova tests ───────────────────────────────────────────
    print(f"  📡 Sambanova: {len(SAMBANOVA_KEYS)} keys × {len(SAMBANOVA_MODELS)} models")
    
    for key_idx, key in enumerate(SAMBANOVA_KEYS):
        for model in SAMBANOVA_MODELS:
            def _sn_test(ki=key_idx, k=key, m=model):
                s, l, msg = test_openai_compat(
                    "https://api.sambanova.ai/v1", k, m, timeout=10
                )
                _add_result("Sambanova", ki+1, m, s, l, msg)
            t = threading.Thread(target=_sn_test, daemon=True)
            t.start()
            threads.append(t)

    # ── Gemini tests (8 keys × 5 models) ─────────────────────────
    print(f"  📡 Gemini: {len(GEMINI_KEYS)} keys × {len(GEMINI_MODELS)} models")
    
    for key_idx, key in enumerate(GEMINI_KEYS):
        for model in GEMINI_MODELS:
            def _gem_test(ki=key_idx, k=key, m=model):
                s, l, msg = test_gemini(k, m, timeout=10)
                _add_result("Gemini", ki+1, m, s, l, msg)
            t = threading.Thread(target=_gem_test, daemon=True)
            t.start()
            threads.append(t)

    # Wait for all
    print(f"\n  ⏳ {len(threads)} tests running in parallel...")
    for t in threads:
        t.join(timeout=15)

    # ── Print results ─────────────────────────────────────────────
    print(f"\n{'═' * 70}")
    
    # Group by provider
    for provider_name in ["OpenRouter", "Sambanova", "Gemini"]:
        prov_results = [r for r in results if r['provider'] == provider_name]
        if not prov_results:
            continue
            
        ok_count = sum(1 for r in prov_results if r['status'] == 'ok')
        total = len(prov_results)
        
        print(f"\n  {'✅' if ok_count > 0 else '❌'} {provider_name}: {ok_count}/{total} working")
        print(f"  {'─' * 60}")
        
        # Sort: ok first (by latency), then others
        prov_results.sort(key=lambda r: (0 if r['status'] == 'ok' else 1, r['latency_ms']))
        
        for r in prov_results:
            status_icon = {
                'ok': '✅', '429': '🚫', 'auth_fail': '🔒',
                '404': '❓', 'error': '💥', 'empty': '⚪',
                'http_error': '⚠️'
            }.get(r['status'], '❓')
            
            model_short = r['model'].split('/')[-1][:35]
            key_label = f"key{r['key_idx']}"
            
            print(f"    {status_icon} [{key_label}] {model_short:36s} {r['latency_ms']:5d}ms  {r['message'][:40]}")

    # ── Summary ───────────────────────────────────────────────────
    print(f"\n{'═' * 70}")
    
    # Working OpenRouter combos
    or_ok = [r for r in results if r['provider'] == 'OpenRouter' and r['status'] == 'ok']
    or_429 = [r for r in results if r['provider'] == 'OpenRouter' and r['status'] == '429']
    
    working_or_keys = sorted(set(r['key_idx'] for r in or_ok))
    working_or_models = sorted(set(r['model'] for r in or_ok))
    
    print(f"\n  📊 ÖZET:")
    print(f"     OpenRouter: {len(or_ok)} çalışan, {len(or_429)} rate-limited")
    if working_or_keys:
        print(f"     Çalışan key'ler: {', '.join(f'key{k}' for k in working_or_keys)}")
    if working_or_models:
        print(f"     Çalışan modeller: {', '.join(m.split('/')[-1] for m in working_or_models)}")
    
    # Working Gemini combos
    gem_ok = [r for r in results if r['provider'] == 'Gemini' and r['status'] == 'ok']
    gem_429 = [r for r in results if r['provider'] == 'Gemini' and r['status'] == '429']
    
    working_gem_keys = sorted(set(r['key_idx'] for r in gem_ok))
    working_gem_models = sorted(set(r['model'] for r in gem_ok))
    
    print(f"     Gemini: {len(gem_ok)} çalışan, {len(gem_429)} rate-limited")
    if working_gem_keys:
        print(f"     Çalışan key'ler: {', '.join(f'key{k}' for k in working_gem_keys)}")
    if working_gem_models:
        print(f"     Çalışan modeller: {', '.join(working_gem_models)}")
    
    # Working Sambanova
    sn_ok = [r for r in results if r['provider'] == 'Sambanova' and r['status'] == 'ok']
    print(f"     Sambanova: {'✅ Çalışıyor' if sn_ok else '❌ Çalışmıyor'}")

    # ── Save benchmark results for auto-sorting ───────────────────
    benchmark_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "tools", "benchmark_results.json"
    )
    os.makedirs(os.path.dirname(benchmark_path), exist_ok=True)
    
    benchmark = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "results": results,
        "working_openrouter_keys": working_or_keys,
        "working_openrouter_models": [m for m in OPENROUTER_MODELS if m in working_or_models],
        "working_gemini_keys": working_gem_keys,
        "working_gemini_models": working_gem_models,
        "recommended_order": [],
    }
    
    # Build recommended order: working providers first, sorted by best latency
    provider_best_latency = {}
    for r in results:
        if r['status'] == 'ok':
            name = r['provider']
            if name not in provider_best_latency or r['latency_ms'] < provider_best_latency[name]:
                provider_best_latency[name] = r['latency_ms']
    
    sorted_providers = sorted(provider_best_latency.items(), key=lambda x: x[1])
    benchmark["recommended_order"] = [
        {"provider": name, "best_latency_ms": lat} for name, lat in sorted_providers
    ]
    
    # Build optimal key order per provider (working keys first, sorted by avg latency)
    for provider_name in ["OpenRouter", "Sambanova", "Gemini"]:
        prov_ok = [r for r in results if r['provider'] == provider_name and r['status'] == 'ok']
        if not prov_ok:
            continue
        
        key_avg = {}
        for r in prov_ok:
            ki = r['key_idx']
            if ki not in key_avg:
                key_avg[ki] = []
            key_avg[ki].append(r['latency_ms'])
        
        sorted_keys = sorted(key_avg.items(), key=lambda x: sum(x[1])/len(x[1]))
        benchmark[f"{provider_name.lower()}_key_order"] = [k for k, _ in sorted_keys]
    
    # Build optimal model order per provider
    for provider_name in ["OpenRouter", "Gemini"]:
        prov_ok = [r for r in results if r['provider'] == provider_name and r['status'] == 'ok']
        if not prov_ok:
            continue
        
        model_avg = {}
        for r in prov_ok:
            m = r['model']
            if m not in model_avg:
                model_avg[m] = []
            model_avg[m].append(r['latency_ms'])
        
        sorted_models = sorted(model_avg.items(), key=lambda x: sum(x[1])/len(x[1]))
        benchmark[f"{provider_name.lower()}_model_order"] = [m for m, _ in sorted_models]
    
    with open(benchmark_path, 'w', encoding='utf-8') as f:
        json.dump(benchmark, f, indent=2, ensure_ascii=False)
    
    print(f"\n  💾 Benchmark saved: {benchmark_path}")
    
    # ── Auto-reorder providers in the codebase ────────────────────
    if sorted_providers:
        print(f"\n  🏆 Hız sıralaması:")
        for i, (name, lat) in enumerate(sorted_providers, 1):
            print(f"     {i}. {name} ({lat}ms)")

    print(f"\n{'═' * 70}")
    return benchmark


if __name__ == "__main__":
    run_all_tests()
