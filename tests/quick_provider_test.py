# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Quick Provider Health Check — 1 frame ile tüm key+model test et
Çalışanları ön sıraya, 429/timeout olanları sona at
Sonuç: tools/provider_ranking.json
"""

import os, sys, json, time, urllib.request, base64, threading, subprocess
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(__file__))

# ══════════════════════════════════════════════════════════════
#  PROVIDER CONFIG
# ══════════════════════════════════════════════════════════════
OPENROUTER_BASE = "https://openrouter.ai/api/v1/chat/completions"
SAMBANOVA_BASE = "https://api.sambanova.ai/v1/chat/completions"

OPENROUTER_MODELS = [
    "google/gemma-3-27b-it:free",
    "google/gemma-3-12b-it:free", 
    "google/gemma-3-4b-it:free",
    "nvidia/nemotron-nano-12b-v2-vl:free",
    "qwen/qwen3-4b:free",
    "meta-llama/llama-4-scout:free",
]

SAMBANOVA_MODELS = [
    "Llama-4-Maverick-17B-128E-Instruct",
]

# Load keys from secrets.json
def load_keys():
    secrets_path = os.path.join(os.path.dirname(__file__), "api", "secrets.json")
    with open(secrets_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    openrouter_keys = data.get("OPENROUTER_API_KEYS", [])
    sambanova_keys = data.get("SAMBANOVA_API_KEYS", [])
    
    return openrouter_keys, sambanova_keys

# ══════════════════════════════════════════════════════════════
#  TEST FRAME — 1 küçük gri kare (minimal)
# ══════════════════════════════════════════════════════════════
def get_test_frame_b64():
    """Generate a tiny 64x64 gray PNG as base64"""
    # Minimal PNG: 64x64 solid gray
    import struct, zlib
    
    width, height = 64, 64
    raw_data = b''
    for y in range(height):
        raw_data += b'\x00'  # filter byte
        raw_data += bytes([128, 128, 128] * width)  # gray RGB
    
    def png_chunk(chunk_type, data):
        chunk = chunk_type + data
        return struct.pack('>I', len(data)) + chunk + struct.pack('>I', zlib.crc32(chunk) & 0xffffffff)
    
    png = b'\x89PNG\r\n\x1a\n'
    png += png_chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
    png += png_chunk(b'IDAT', zlib.compress(raw_data, 9))
    png += png_chunk(b'IEND', b'')
    
    return base64.b64encode(png).decode()

TEST_FRAME = None  # lazy init

def get_frame():
    global TEST_FRAME
    if TEST_FRAME is None:
        TEST_FRAME = get_test_frame_b64()
    return TEST_FRAME

# ══════════════════════════════════════════════════════════════
#  SINGLE TEST
# ══════════════════════════════════════════════════════════════
def test_single(provider: str, base_url: str, api_key: str, model: str, key_idx: int, timeout: float = 8.0):
    """
    Test one key+model combination.
    Returns: {provider, key_idx, model, status, latency_ms, error}
    """
    result = {
        "provider": provider,
        "key_idx": key_idx,
        "model": model,
        "status": "unknown",
        "latency_ms": 99999,
        "error": None,
    }
    
    frame_b64 = get_frame()
    
    # Simple test prompt
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Say OK if you can see this image."},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{frame_b64}"}}
                ]
            }
        ],
        "max_tokens": 10,
        "temperature": 0.1,
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    if provider == "OpenRouter":
        headers["HTTP-Referer"] = "https://aegis.local"
        headers["X-Title"] = "AegisTest"
    
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(base_url, data=data, method='POST')
    for k, v in headers.items():
        req.add_header(k, v)
    
    # Thread-based timeout
    response_box = [None]
    error_box = [None]
    
    def do_request():
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
            response_box[0] = resp.read()
        except Exception as e:
            error_box[0] = e
    
    t0 = time.time()
    t = threading.Thread(target=do_request, daemon=True)
    t.start()
    t.join(timeout=timeout)
    latency = (time.time() - t0) * 1000
    
    if t.is_alive():
        result["status"] = "timeout"
        result["latency_ms"] = timeout * 1000
        result["error"] = f"Hard timeout ({timeout}s)"
        return result
    
    if error_box[0]:
        err = error_box[0]
        err_str = str(err)
        if "429" in err_str or "rate" in err_str.lower():
            result["status"] = "429"
            result["error"] = "Rate limited"
        elif "404" in err_str:
            result["status"] = "404"
            result["error"] = "Model not found"
        elif "401" in err_str or "403" in err_str:
            result["status"] = "auth"
            result["error"] = "Auth failed"
        else:
            result["status"] = "error"
            result["error"] = err_str[:100]
        result["latency_ms"] = latency
        return result
    
    # Parse response
    try:
        resp_data = json.loads(response_box[0])
        if "choices" in resp_data and resp_data["choices"]:
            content = resp_data["choices"][0].get("message", {}).get("content", "")
            if content and len(content) > 0:
                result["status"] = "ok"
                result["latency_ms"] = latency
                return result
        
        # Empty response
        result["status"] = "empty"
        result["error"] = "Empty response"
        result["latency_ms"] = latency
    except Exception as e:
        result["status"] = "json_fail"
        result["error"] = str(e)[:100]
        result["latency_ms"] = latency
    
    return result

# ══════════════════════════════════════════════════════════════
#  MAIN TEST
# ══════════════════════════════════════════════════════════════
def run_full_test():
    """Test all keys × all models, return sorted results"""
    
    print("\n" + "=" * 60)
    print("  QUICK PROVIDER HEALTH CHECK")
    print("  1 frame × tüm key × tüm model")
    print("=" * 60 + "\n")
    
    openrouter_keys, sambanova_keys = load_keys()
    
    print(f"  OpenRouter keys: {len(openrouter_keys)}")
    print(f"  OpenRouter models: {len(OPENROUTER_MODELS)}")
    print(f"  Sambanova keys: {len(sambanova_keys)}")
    print(f"  Sambanova models: {len(SAMBANOVA_MODELS)}")
    
    total_tests = len(openrouter_keys) * len(OPENROUTER_MODELS) + len(sambanova_keys) * len(SAMBANOVA_MODELS)
    print(f"  Toplam test: {total_tests}")
    print()
    
    all_results = []
    
    # OpenRouter tests
    print("  🌐 OpenRouter testi başlıyor...")
    for key_idx, api_key in enumerate(openrouter_keys):
        for model in OPENROUTER_MODELS:
            print(f"    [key{key_idx+1}] {model[:30]}...", end=" ", flush=True)
            r = test_single("OpenRouter", OPENROUTER_BASE, api_key, model, key_idx + 1)
            
            status_icon = {
                "ok": "✅",
                "429": "⛔",
                "404": "❌",
                "timeout": "⏱️",
                "empty": "📭",
                "json_fail": "🔴",
                "error": "⚠️",
                "auth": "🔒",
            }.get(r["status"], "❓")
            
            print(f"{status_icon} {r['status']} ({r['latency_ms']:.0f}ms)")
            all_results.append(r)
    
    # Sambanova tests
    print("\n  🌐 Sambanova testi başlıyor...")
    for key_idx, api_key in enumerate(sambanova_keys):
        for model in SAMBANOVA_MODELS:
            print(f"    [key{key_idx+1}] {model[:30]}...", end=" ", flush=True)
            r = test_single("Sambanova", SAMBANOVA_BASE, api_key, model, key_idx + 1)
            
            status_icon = {
                "ok": "✅",
                "429": "⛔",
                "404": "❌",
                "timeout": "⏱️",
                "empty": "📭",
                "json_fail": "🔴",
                "error": "⚠️",
                "auth": "🔒",
            }.get(r["status"], "❓")
            
            print(f"{status_icon} {r['status']} ({r['latency_ms']:.0f}ms)")
            all_results.append(r)
    
    # ══════════════════════════════════════════════════════════════
    #  RANK & SAVE
    # ══════════════════════════════════════════════════════════════
    
    # Separate working vs broken
    working = [r for r in all_results if r["status"] == "ok"]
    broken = [r for r in all_results if r["status"] != "ok"]
    
    # Sort working by latency (fastest first)
    working.sort(key=lambda x: x["latency_ms"])
    
    # Sort broken: 429 last (quota issue), others by latency
    def broken_sort_key(r):
        if r["status"] == "429":
            return (2, r["latency_ms"])
        elif r["status"] == "timeout":
            return (1, r["latency_ms"])
        else:
            return (0, r["latency_ms"])
    
    broken.sort(key=broken_sort_key)
    
    ranked = working + broken
    
    # Build provider+model ranking for multi_provider_analyzer
    provider_model_ranking = {
        "OpenRouter": {"keys": [], "models": []},
        "Sambanova": {"keys": [], "models": []},
    }
    
    # Extract best key order per provider
    for provider in ["OpenRouter", "Sambanova"]:
        prov_results = [r for r in ranked if r["provider"] == provider and r["status"] == "ok"]
        
        # Best keys (by fastest response)
        key_latencies = {}
        for r in prov_results:
            k = r["key_idx"]
            if k not in key_latencies or r["latency_ms"] < key_latencies[k]:
                key_latencies[k] = r["latency_ms"]
        
        sorted_keys = sorted(key_latencies.keys(), key=lambda k: key_latencies[k])
        provider_model_ranking[provider]["keys"] = sorted_keys
        
        # Best models (by success count then latency)
        model_scores = {}
        for r in prov_results:
            m = r["model"]
            if m not in model_scores:
                model_scores[m] = {"count": 0, "total_lat": 0}
            model_scores[m]["count"] += 1
            model_scores[m]["total_lat"] += r["latency_ms"]
        
        sorted_models = sorted(
            model_scores.keys(),
            key=lambda m: (-model_scores[m]["count"], model_scores[m]["total_lat"] / max(1, model_scores[m]["count"]))
        )
        provider_model_ranking[provider]["models"] = sorted_models
    
    # Save results
    output = {
        "timestamp": datetime.now().isoformat(),
        "summary": {
            "total": len(all_results),
            "working": len(working),
            "broken": len(broken),
        },
        "ranking": provider_model_ranking,
        "results": ranked,
    }
    
    os.makedirs("tools", exist_ok=True)
    output_path = os.path.join("tools", "provider_ranking.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)
    
    # ══════════════════════════════════════════════════════════════
    #  PRINT SUMMARY
    # ══════════════════════════════════════════════════════════════
    print("\n" + "=" * 60)
    print("  SONUÇLAR")
    print("=" * 60)
    
    print(f"\n  ✅ Çalışan: {len(working)}/{len(all_results)}")
    print(f"  ❌ Bozuk: {len(broken)}/{len(all_results)}")
    
    if working:
        print("\n  📊 EN HIZLI ÇALIŞANLAR:")
        for i, r in enumerate(working[:10], 1):
            print(f"    {i}. [{r['provider']}][key{r['key_idx']}] {r['model'][:35]} — {r['latency_ms']:.0f}ms")
    
    print(f"\n  💾 Kaydedildi: {output_path}")
    
    # Print recommended order
    print("\n  📋 ÖNERİLEN SIRALAMA:")
    for prov in ["OpenRouter", "Sambanova"]:
        rank = provider_model_ranking[prov]
        if rank["keys"]:
            print(f"    {prov}:")
            print(f"      Keys: {rank['keys']}")
            print(f"      Models: {[m[:25] for m in rank['models'][:4]]}")
    
    print("\n" + "=" * 60 + "\n")
    
    return output

if __name__ == "__main__":
    run_full_test()
