# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
╔══════════════════════════════════════════════════════════════════╗
║           AegisProtocol - Comprehensive API Test                ║
║                                                                  ║
║  Tüm API'leri detaylı test eder ve tablo şeklinde raporlar     ║
╚══════════════════════════════════════════════════════════════════╝
"""

import os
import sys
import json
import time
import urllib.request
import urllib.error
import ssl
import random
from typing import Dict, List, Optional, Tuple

# ═══════════════════════════════════════════════════════════════════
#  BROWSER FINGERPRINTING (Enhanced)
# ═══════════════════════════════════════════════════════════════════

_USER_AGENTS = [
    # Chrome Windows (most common)
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    # Chrome Mac
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    # Firefox Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) Gecko/20100101 Firefox/135.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:134.0) Gecko/20100101 Firefox/134.0",
    # Edge
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36 Edg/133.0.0.0",
    # Safari
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.3 Safari/605.1.15",
]

_ACCEPT_LANGUAGES = [
    "en-US,en;q=0.9",
    "en-GB,en;q=0.9",
    "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "de-DE,de;q=0.9,en;q=0.8",
]

_SEC_CH_UA = [
    '"Chromium";v="133", "Google Chrome";v="133", "Not-A.Brand";v="99"',
    '"Chromium";v="132", "Google Chrome";v="132", "Not-A.Brand";v="99"',
    '"Chromium";v="131", "Google Chrome";v="131", "Not;A=Brand";v="99"',
    '"Not_A Brand";v="8", "Chromium";v="133", "Microsoft Edge";v="133"',
]

def get_random_fingerprint() -> Dict[str, str]:
    """Her request için farklı browser parmak izi üret."""
    ua = random.choice(_USER_AGENTS)
    is_chrome = "Chrome/" in ua and "Edg" not in ua
    is_firefox = "Firefox/" in ua
    is_edge = "Edg/" in ua
    
    headers = {
        "User-Agent": ua,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": random.choice(_ACCEPT_LANGUAGES),
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "DNT": str(random.choice([0, 1])),
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    
    # Chrome/Edge-specific headers
    if is_chrome or is_edge:
        headers.update({
            "sec-ch-ua": random.choice(_SEC_CH_UA),
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "cross-site",
        })
    
    return headers

# ═══════════════════════════════════════════════════════════════════
#  API CONFIGURATIONS
# ═══════════════════════════════════════════════════════════════════

SECRETS_PATH = os.path.join(os.path.dirname(__file__), "api", "secrets.json")

def load_secrets() -> dict:
    with open(SECRETS_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)

PROVIDERS = {
    "Groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "key_field": "groq",
        "models": [
            "meta-llama/llama-4-scout-17b-16e-instruct",
            "meta-llama/llama-4-maverick-17b-128e-instruct",
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ],
        # REQUIRED: Groq uses Cloudflare — browser headers mandatory
        "extra_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Origin": "https://console.groq.com",
            "Referer": "https://console.groq.com/",
            "Sec-Fetch-Mode": "cors",
        }
    },
    "OpenRouter": {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "key_field": "openrouter",
        "models": [
            "google/gemma-3-4b-it:free",
            "google/gemma-3-12b-it:free",
            "nvidia/llama-3.1-nemotron-nano-8b-v1:free",
            "mistralai/mistral-small-3.1-24b-instruct:free",
            "qwen/qwen-2.5-72b-instruct:free",
            "meta-llama/llama-3.2-3b-instruct:free",
        ],
        "extra_headers": {
            "HTTP-Referer": "https://github.com/aegis-protocol",
            "X-Title": "AegisProtocol Video Editor",
        }
    },
    "SambaNova": {
        "url": "https://api.sambanova.ai/v1/chat/completions",
        "key_field": "sambanova",
        "models": [
            "Llama-3.2-11B-Vision-Instruct",         # ✅ Working (tested 2026-02-20)
            "Llama-4-Maverick-17B-128E-Instruct",    # Often 429
        ],
        "extra_headers": {}
    },
    "Gemini": {
        "url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
        "key_field": "GEMINI_API_KEYS",
        "models": [
            "gemini-2.0-flash",          # Correct name (not flash-exp)
            "gemini-2.0-flash-lite",
            "gemini-1.5-flash",
            "gemini-1.5-flash-8b",
        ],
        "extra_headers": {},
        "custom_format": True,
    },
    "Fireworks": {
        "url": "https://api.fireworks.ai/inference/v1/chat/completions",
        "key_field": "fireworks",
        "models": [
            "accounts/fireworks/models/llama-v3p1-8b-instruct",
            "accounts/fireworks/models/phi-3-vision-128k-instruct",
        ],
        "extra_headers": {}
    },
    "ElevenLabs": {
        "url": "https://api.elevenlabs.io/v1/user",
        "key_field": "elevenlabs",
        "models": ["TTS"],
        "extra_headers": {},
        "custom_test": True,
    },
    "Azure TTS": {
        "url": "https://switzerlandnorth.tts.speech.microsoft.com/cognitiveservices/v1",
        "key_field": "azure_tts",
        "models": ["TTS"],
        "extra_headers": {},
        "custom_test": True,
    },
}

# ═══════════════════════════════════════════════════════════════════
#  API TEST FUNCTIONS
# ═══════════════════════════════════════════════════════════════════

def test_standard_api(url: str, api_key: str, model: str, 
                      extra_headers: Dict, timeout: int = 15) -> Tuple[bool, float, str]:
    """Standard OpenAI-compatible API test."""
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "Say OK"}],
        "max_tokens": 8,
        "temperature": 0.0,
    }).encode('utf-8')
    
    # Random fingerprint headers
    headers = get_random_fingerprint()
    headers.update({
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    })
    headers.update(extra_headers)
    
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=payload, headers=headers, method='POST')
        ctx = ssl.create_default_context()
        handler = urllib.request.HTTPSHandler(context=ctx)
        opener = urllib.request.build_opener(handler)
        
        resp = opener.open(req, timeout=timeout)
        raw = resp.read()
        latency = time.time() - t0
        
        # Handle gzip compressed responses
        import gzip as _gzip
        if raw[:2] == b'\x1f\x8b':
            raw = _gzip.decompress(raw)
        body = raw.decode('utf-8', errors='replace')
        
        parsed = json.loads(body)
        choices = parsed.get('choices', [])
        content = choices[0].get('message', {}).get('content', '') if choices else ''
        
        if content:
            return True, latency, "OK"
        else:
            return False, latency, "Empty response"
            
    except urllib.error.HTTPError as e:
        latency = time.time() - t0
        try:
            err_body = e.read().decode('utf-8', errors='replace')[:200]
        except:
            err_body = ""
        
        error_detail = f"HTTP {e.code}"
        if e.code == 429:
            error_detail = "429 Rate Limited"
        elif e.code == 401:
            error_detail = "401 Unauthorized (Invalid Key)"
        elif e.code == 403:
            error_detail = "403 Forbidden (IP Blocked?)"
        elif e.code == 400:
            error_detail = f"400 Bad Request: {err_body[:50]}"
        elif e.code == 500:
            error_detail = "500 Server Error"
        elif e.code == 503:
            error_detail = "503 Service Unavailable"
            
        return False, latency, error_detail
        
    except Exception as e:
        latency = time.time() - t0
        return False, latency, str(e)[:60]


def test_gemini_api(api_key: str, model: str, timeout: int = 15) -> Tuple[bool, float, str]:
    """Google Gemini API test (different format)."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    
    payload = json.dumps({
        "contents": [{"parts": [{"text": "Say OK"}]}],
        "generationConfig": {"maxOutputTokens": 8, "temperature": 0.0}
    }).encode('utf-8')
    
    headers = get_random_fingerprint()
    headers["Content-Type"] = "application/json"
    
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=payload, headers=headers, method='POST')
        ctx = ssl.create_default_context()
        handler = urllib.request.HTTPSHandler(context=ctx)
        opener = urllib.request.build_opener(handler)
        
        resp = opener.open(req, timeout=timeout)
        raw = resp.read()
        latency = time.time() - t0
        
        # Handle gzip compressed responses
        import gzip as _gzip
        if raw[:2] == b'\x1f\x8b':
            raw = _gzip.decompress(raw)
        body = raw.decode('utf-8', errors='replace')
        
        parsed = json.loads(body)
        candidates = parsed.get('candidates', [])
        if candidates:
            return True, latency, "OK"
        return False, latency, "No candidates"
        
    except urllib.error.HTTPError as e:
        latency = time.time() - t0
        try:
            err_body = e.read().decode('utf-8', errors='replace')
            err_json = json.loads(err_body)
            err_msg = err_json.get('error', {}).get('message', '')[:50]
        except:
            err_msg = ""
        
        if e.code == 429:
            return False, latency, f"429 Rate Limited {err_msg}"
        elif e.code == 403:
            return False, latency, f"403 Forbidden {err_msg}"
        elif e.code == 400:
            return False, latency, f"400 Bad Request {err_msg}"
        return False, latency, f"HTTP {e.code} {err_msg}"
        
    except Exception as e:
        latency = time.time() - t0
        return False, latency, str(e)[:60]


def test_elevenlabs(api_key: str, timeout: int = 10) -> Tuple[bool, float, str]:
    """ElevenLabs API test (user info endpoint)."""
    url = "https://api.elevenlabs.io/v1/user"
    
    headers = get_random_fingerprint()
    headers["xi-api-key"] = api_key
    
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers=headers, method='GET')
        ctx = ssl.create_default_context()
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        raw = resp.read()
        latency = time.time() - t0
        
        # Handle gzip
        import gzip as _gzip
        if raw[:2] == b'\x1f\x8b':
            raw = _gzip.decompress(raw)
        
        parsed = json.loads(raw.decode('utf-8', errors='replace'))
        chars_remaining = parsed.get('subscription', {}).get('character_count', 0)
        chars_limit = parsed.get('subscription', {}).get('character_limit', 0)
        return True, latency, f"OK ({chars_remaining}/{chars_limit} chars)"
        
    except urllib.error.HTTPError as e:
        latency = time.time() - t0
        if e.code == 401:
            return False, latency, "401 Invalid API Key"
        return False, latency, f"HTTP {e.code}"
    except Exception as e:
        latency = time.time() - t0
        return False, latency, str(e)[:50]


def test_azure_tts(key: str, region: str, timeout: int = 10) -> Tuple[bool, float, str]:
    """Azure TTS API test (token endpoint)."""
    url = f"https://{region}.api.cognitive.microsoft.com/sts/v1.0/issueToken"
    
    headers = get_random_fingerprint()
    headers["Ocp-Apim-Subscription-Key"] = key
    headers["Content-Length"] = "0"
    
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=b"", headers=headers, method='POST')
        ctx = ssl.create_default_context()
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        token = resp.read().decode('utf-8')
        latency = time.time() - t0
        
        if token:
            return True, latency, f"OK (token:{len(token)} chars)"
        return False, latency, "Empty token"
        
    except urllib.error.HTTPError as e:
        latency = time.time() - t0
        if e.code == 401:
            return False, latency, "401 Invalid Key"
        elif e.code == 403:
            return False, latency, "403 Region/Quota"
        return False, latency, f"HTTP {e.code}"
    except Exception as e:
        latency = time.time() - t0
        return False, latency, str(e)[:50]


# ═══════════════════════════════════════════════════════════════════
#  MAIN TEST RUNNER
# ═══════════════════════════════════════════════════════════════════

def run_comprehensive_test():
    """Run all API tests and generate detailed report."""
    
    print("\n" + "═" * 70)
    print("         AegisProtocol - KAPSAMLI API TESTİ")
    print("═" * 70)
    print(f"  Tarih: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("  Fingerprint maskeleme: AKTİF")
    print("  Proxy: KAPALI (direkt bağlantı)")
    print("═" * 70 + "\n")
    
    secrets = load_secrets()
    
    all_results = []
    
    for provider_name, config in PROVIDERS.items():
        print(f"\n🔍 {provider_name} test ediliyor...")
        print("-" * 50)
        
        # Get API keys
        key_field = config["key_field"]
        if key_field == "azure_tts":
            keys = [secrets.get("azure_tts", {})]
        else:
            keys = secrets.get(key_field, [])
        
        if not keys:
            print(f"  ⚠️  {provider_name}: API key bulunamadı")
            all_results.append({
                "provider": provider_name,
                "key_idx": "-",
                "model": "-",
                "status": "❌",
                "latency": "-",
                "error": "No API key configured"
            })
            continue
        
        # Custom tests for TTS services
        if provider_name == "ElevenLabs":
            for ki, key in enumerate(keys):
                ok, latency, msg = test_elevenlabs(key)
                status = "✅" if ok else "❌"
                print(f"  key{ki+1}: {status} {latency:.2f}s - {msg}")
                all_results.append({
                    "provider": provider_name,
                    "key_idx": ki + 1,
                    "model": "TTS",
                    "status": status,
                    "latency": f"{latency:.2f}s",
                    "error": "" if ok else msg
                })
                time.sleep(0.3)  # Rate limit protection
            continue
            
        if provider_name == "Azure TTS":
            azure = secrets.get("azure_tts", {})
            if azure:
                ok, latency, msg = test_azure_tts(azure.get("key", ""), azure.get("region", ""))
                status = "✅" if ok else "❌"
                print(f"  {status} {latency:.2f}s - {msg}")
                all_results.append({
                    "provider": provider_name,
                    "key_idx": 1,
                    "model": "TTS",
                    "status": status,
                    "latency": f"{latency:.2f}s",
                    "error": "" if ok else msg
                })
            continue
        
        # Standard API tests
        models = config["models"]
        url = config["url"]
        extra_headers = config.get("extra_headers", {})
        is_gemini = config.get("custom_format", False)
        
        for ki, key in enumerate(keys):
            key_label = f"key{ki+1}"
            for model in models:
                # Random delay between requests (fingerprint variation)
                time.sleep(random.uniform(0.2, 0.5))
                
                if is_gemini:
                    ok, latency, msg = test_gemini_api(key, model)
                else:
                    ok, latency, msg = test_standard_api(url, key, model, extra_headers)
                
                status = "✅" if ok else "❌"
                model_short = model.split("/")[-1][:25]
                print(f"  {key_label} {model_short}: {status} {latency:.2f}s - {msg}")
                
                all_results.append({
                    "provider": provider_name,
                    "key_idx": ki + 1,
                    "model": model_short,
                    "status": status,
                    "latency": f"{latency:.2f}s",
                    "error": "" if ok else msg
                })
    
    # ── SUMMARY TABLE ──
    print("\n\n" + "═" * 90)
    print("                         SONUÇ TABLOSU")
    print("═" * 90)
    print(f"{'Provider':<14} {'Key':<6} {'Model':<28} {'Status':<8} {'Latency':<10} {'Error':<30}")
    print("-" * 90)
    
    for r in all_results:
        error_short = r["error"][:28] + ".." if len(r["error"]) > 30 else r["error"]
        print(f"{r['provider']:<14} {str(r['key_idx']):<6} {r['model']:<28} {r['status']:<8} {r['latency']:<10} {error_short:<30}")
    
    print("=" * 90)
    
    # ── STATISTICS ──
    total = len(all_results)
    ok_count = sum(1 for r in all_results if r["status"] == "✅")
    fail_count = total - ok_count
    
    print(f"\n📊 ÖZET: {ok_count}/{total} test başarılı ({fail_count} başarısız)")
    
    # ── ERROR ANALYSIS ──
    print("\n" + "─" * 50)
    print("🔴 HATA ANALİZİ:")
    print("─" * 50)
    
    errors_by_type = {}
    for r in all_results:
        if r["error"]:
            err_type = r["error"].split()[0] if r["error"] else "Unknown"
            errors_by_type[err_type] = errors_by_type.get(err_type, 0) + 1
    
    for err_type, count in sorted(errors_by_type.items(), key=lambda x: -x[1]):
        print(f"  {err_type}: {count} adet")
    
    # ── RECOMMENDATIONS ──
    print("\n" + "─" * 50)
    print("💡 ÖNERİLER:")
    print("─" * 50)
    
    rate_limited = [r for r in all_results if "429" in r["error"]]
    forbidden = [r for r in all_results if "403" in r["error"]]
    unauthorized = [r for r in all_results if "401" in r["error"]]
    
    if rate_limited:
        providers_limited = set(r["provider"] for r in rate_limited)
        print(f"  ⚠️  Rate Limited ({len(rate_limited)} test): {', '.join(providers_limited)}")
        print("      → API kullanımını azaltın veya bekleyin")
    
    if forbidden:
        providers_blocked = set(r["provider"] for r in forbidden)
        print(f"  🚫 IP Blocked ({len(forbidden)} test): {', '.join(providers_blocked)}")
        print("      → VPN/farklı ağ deneyin veya fingerprint maskelemeyi güçlendirin")
    
    if unauthorized:
        providers_unauth = set(r["provider"] for r in unauthorized)
        print(f"  🔑 Invalid Key ({len(unauthorized)} test): {', '.join(providers_unauth)}")
        print("      → API key'leri kontrol edin")
    
    # ── WORKING PROVIDERS ──
    print("\n" + "─" * 50)
    print("✅ ÇALIŞAN PROVIDER'LAR:")
    print("─" * 50)
    
    working = {}
    for r in all_results:
        if r["status"] == "✅":
            prov = r["provider"]
            working.setdefault(prov, []).append(r)
    
    for prov, results in working.items():
        models_ok = [r["model"] for r in results]
        print(f"  {prov}: {len(results)} model çalışıyor")
        for m in models_ok[:3]:  # Show first 3
            print(f"    - {m}")
    
    if not working:
        print("  ❌ Hiçbir provider çalışmıyor!")
    
    return all_results


if __name__ == "__main__":
    run_comprehensive_test()
