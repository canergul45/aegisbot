# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
Provider & Key Health Checker
------------------------------
Tüm AI provider'ları ve API anahtarlarını test eder.
- Çalışan anahtarlar → secrets.json'da başa alınır
- Quota dolu / hatalı anahtarlar → sona atılır
- Sonuçları tablo olarak yazdırır

Kullanım:
    python check_providers.py
"""

import sys, os, json, time, base64, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(__file__))

SECRETS_PATH = os.path.join(os.path.dirname(__file__), "api", "secrets.json")

# ─── Tiny probe image (1x1 white pixel PNG, base64) ───────────────
_TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwADhQGAWjR9awAAAABJRU5ErkJggg=="
)

# ─── Simple text-only probe (no image, just JSON capability check) ─
_TEXT_PROBE = (
    "Reply ONLY with valid JSON: "
    '{\"status\": \"ok\", \"model\": \"<model_name>\"}'
)

# ─── Colors ───────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


def _post_json(url: str, payload: dict, headers: dict, timeout: int = 20) -> tuple[int, dict]:
    """POST JSON, returns (status_code, response_dict)."""
    body = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            err_body = json.loads(e.read().decode())
        except Exception:
            err_body = {}
        return e.code, err_body
    except Exception as exc:
        return 0, {"error": str(exc)}


def test_openrouter_key(key: str, model: str = "google/gemma-3-4b-it:free") -> dict:
    """Test a single OpenRouter key with a tiny text probe."""
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/viral-editor",
        "X-Title": "ViralAutoEditor",
    }
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": _TEXT_PROBE}],
        "max_tokens": 50,
        "temperature": 0,
    }
    t0 = time.time()
    status, resp = _post_json(url, payload, headers, timeout=20)
    elapsed = round(time.time() - t0, 1)

    if status == 200:
        return {"ok": True, "status": status, "elapsed": elapsed}
    elif status == 429:
        msg = resp.get("error", {}).get("message", "rate limit") if isinstance(resp.get("error"), dict) else str(resp.get("error", ""))
        return {"ok": False, "status": status, "reason": f"429 quota/rate", "elapsed": elapsed}
    elif status == 401:
        return {"ok": False, "status": status, "reason": "401 invalid key", "elapsed": elapsed}
    else:
        msg = str(resp.get("error", resp))[:80]
        return {"ok": False, "status": status, "reason": msg, "elapsed": elapsed}


def test_sambanova_key(key: str, model: str = "Llama-4-Maverick-17B-128E-Instruct") -> dict:
    url = "https://api.sambanova.ai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": _TEXT_PROBE}],
        "max_tokens": 50,
        "temperature": 0,
    }
    t0 = time.time()
    status, resp = _post_json(url, payload, headers, timeout=20)
    elapsed = round(time.time() - t0, 1)
    if status == 200:
        return {"ok": True, "status": status, "elapsed": elapsed}
    elif status == 429:
        return {"ok": False, "status": status, "reason": "429 quota/rate", "elapsed": elapsed}
    elif status == 401:
        return {"ok": False, "status": status, "reason": "401 invalid key", "elapsed": elapsed}
    else:
        msg = str(resp.get("error", resp))[:80]
        return {"ok": False, "status": status, "reason": msg, "elapsed": elapsed}


def test_gemini_key(key: str) -> dict:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.0-flash:generateContent?key={key}"
    )
    headers = {"Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": _TEXT_PROBE}]}],
        "generationConfig": {"maxOutputTokens": 50, "temperature": 0},
    }
    t0 = time.time()
    status, resp = _post_json(url, payload, headers, timeout=20)
    elapsed = round(time.time() - t0, 1)
    if status == 200:
        return {"ok": True, "status": status, "elapsed": elapsed}
    elif status == 429:
        return {"ok": False, "status": status, "reason": "429 quota exhausted", "elapsed": elapsed}
    elif status == 403:
        return {"ok": False, "status": status, "reason": "403 API key invalid", "elapsed": elapsed}
    else:
        msg = str(resp.get("error", {}).get("message", resp))[:80]
        return {"ok": False, "status": status, "reason": msg, "elapsed": elapsed}


def test_elevenlabs_key(key: str) -> dict:
    url = "https://api.elevenlabs.io/v1/user/subscription"
    req = urllib.request.Request(url, headers={"xi-api-key": key})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            elapsed = round(time.time() - t0, 1)
            data = json.loads(resp.read().decode())
            char_limit = data.get("character_limit", 0)
            char_count = data.get("character_count", 0)
            remaining = char_limit - char_count
            if remaining < 100:
                return {"ok": False, "status": 200, "reason": f"low credits ({remaining} chars)", "elapsed": elapsed, "remaining": remaining}
            return {"ok": True, "status": 200, "elapsed": elapsed, "remaining": remaining}
    except urllib.error.HTTPError as e:
        elapsed = round(time.time() - t0, 1)
        return {"ok": False, "status": e.code, "reason": f"HTTP {e.code}", "elapsed": elapsed}
    except Exception as exc:
        elapsed = round(time.time() - t0, 1)
        return {"ok": False, "status": 0, "reason": str(exc)[:60], "elapsed": elapsed}


def _status_icon(ok: bool) -> str:
    return f"{GREEN}✅{RESET}" if ok else f"{RED}❌{RESET}"


def main():
    print(f"\n{BOLD}{CYAN}╔══════════════════════════════════════════════════════╗")
    print(f"║        PROVIDER & KEY HEALTH CHECK                  ║")
    print(f"╚══════════════════════════════════════════════════════╝{RESET}\n")

    with open(SECRETS_PATH, encoding="utf-8") as f:
        secrets = json.load(f)

    results = {}

    # ── OpenRouter ─────────────────────────────────────────────────
    print(f"{BOLD}[ OpenRouter — {len(secrets.get('openrouter', []))} keys ]{RESET}")
    or_keys = secrets.get("openrouter", [])
    or_results = []
    for i, key in enumerate(or_keys, 1):
        short = key[:18] + "..." + key[-8:]
        sys.stdout.write(f"  Key {i}: {short} ... ")
        sys.stdout.flush()
        r = test_openrouter_key(key)
        icon = _status_icon(r["ok"])
        info = f"{r['elapsed']}s" if r["ok"] else r.get("reason", "fail")
        print(f"{icon}  {info}")
        or_results.append((key, r))

    # Sort: working first, failed last
    or_working  = [k for k, r in or_results if r["ok"]]
    or_failed   = [k for k, r in or_results if not r["ok"]]
    secrets["openrouter"] = or_working + or_failed
    results["openrouter"] = {"working": len(or_working), "failed": len(or_failed)}

    # ── Sambanova ──────────────────────────────────────────────────
    print(f"\n{BOLD}[ Sambanova — {len(secrets.get('sambanova', []))} keys ]{RESET}")
    sn_keys = secrets.get("sambanova", [])
    sn_results = []
    for i, key in enumerate(sn_keys, 1):
        short = key[:12] + "..." + key[-6:]
        sys.stdout.write(f"  Key {i}: {short} ... ")
        sys.stdout.flush()
        r = test_sambanova_key(key)
        icon = _status_icon(r["ok"])
        info = f"{r['elapsed']}s" if r["ok"] else r.get("reason", "fail")
        print(f"{icon}  {info}")
        sn_results.append((key, r))

    sn_working = [k for k, r in sn_results if r["ok"]]
    sn_failed  = [k for k, r in sn_results if not r["ok"]]
    secrets["sambanova"] = sn_working + sn_failed
    results["sambanova"] = {"working": len(sn_working), "failed": len(sn_failed)}

    # ── Gemini ─────────────────────────────────────────────────────
    print(f"\n{BOLD}[ Gemini ]{RESET}")
    gemini_keys_raw = secrets.get("GEMINI_API_KEY", "")
    # Support both single string and list
    if isinstance(gemini_keys_raw, str):
        gm_keys = [gemini_keys_raw] if gemini_keys_raw else []
    else:
        gm_keys = list(gemini_keys_raw)

    # Also check GEMINI_API_KEYS list if present
    extra_gm = secrets.get("GEMINI_API_KEYS", [])
    if isinstance(extra_gm, list):
        for k in extra_gm:
            if k not in gm_keys:
                gm_keys.append(k)

    gm_results = []
    for i, key in enumerate(gm_keys, 1):
        short = key[:16] + "..." + key[-6:]
        sys.stdout.write(f"  Key {i}: {short} ... ")
        sys.stdout.flush()
        r = test_gemini_key(key)
        icon = _status_icon(r["ok"])
        info = f"{r['elapsed']}s" if r["ok"] else r.get("reason", "fail")
        print(f"{icon}  {info}")
        gm_results.append((key, r))

    gm_working = [k for k, r in gm_results if r["ok"]]
    gm_failed  = [k for k, r in gm_results if not r["ok"]]
    if gm_working:
        secrets["GEMINI_API_KEY"] = gm_working[0]
        if len(gm_working) > 1:
            secrets["GEMINI_API_KEYS"] = gm_working
    results["gemini"] = {"working": len(gm_working), "failed": len(gm_failed)}

    # ── ElevenLabs ─────────────────────────────────────────────────
    print(f"\n{BOLD}[ ElevenLabs — {len(secrets.get('elevenlabs', []))} keys ]{RESET}")
    el_keys = secrets.get("elevenlabs", [])
    el_results = []
    for i, key in enumerate(el_keys, 1):
        short = key[:14] + "..." + key[-6:]
        sys.stdout.write(f"  Key {i}: {short} ... ")
        sys.stdout.flush()
        r = test_elevenlabs_key(key)
        icon = _status_icon(r["ok"])
        if r["ok"]:
            info = f"{r['elapsed']}s — {r.get('remaining', '?')} chars left"
        else:
            info = r.get("reason", "fail")
        print(f"{icon}  {info}")
        el_results.append((key, r))

    el_working = [k for k, r in el_results if r["ok"]]
    el_failed  = [k for k, r in el_results if not r["ok"]]
    secrets["elevenlabs"] = el_working
    secrets["elevenlabs_disabled"] = el_failed + secrets.get("elevenlabs_disabled", [])
    results["elevenlabs"] = {"working": len(el_working), "failed": len(el_failed)}

    # ── Save updated secrets ───────────────────────────────────────
    with open(SECRETS_PATH, "w", encoding="utf-8") as f:
        json.dump(secrets, f, indent=2, ensure_ascii=False)
    print(f"\n{BOLD}💾 secrets.json güncellendi{RESET} — çalışan anahtarlar başa alındı\n")

    # ── Summary ───────────────────────────────────────────────────
    print(f"\n{BOLD}══════════════════════════════════════════════════════{RESET}")
    print(f"{BOLD}  ÖZET  (hıza göre sıralı){RESET}")
    print(f"{'─'*54}")

    # Collect speed data for sorting
    _speed_data = []
    for provider, r in results.items():
        # Find best (fastest) working key
        _best_speed = 999
        if provider == 'openrouter':
            for k, res in or_results:
                if res['ok'] and res.get('elapsed', 999) < _best_speed:
                    _best_speed = res['elapsed']
        elif provider == 'sambanova':
            for k, res in sn_results:
                if res['ok'] and res.get('elapsed', 999) < _best_speed:
                    _best_speed = res['elapsed']
        elif provider == 'gemini':
            for k, res in gm_results:
                if res['ok'] and res.get('elapsed', 999) < _best_speed:
                    _best_speed = res['elapsed']
        elif provider == 'elevenlabs':
            for k, res in el_results:
                if res['ok'] and res.get('elapsed', 999) < _best_speed:
                    _best_speed = res['elapsed']
        _speed_data.append((provider, r, _best_speed))

    # Sort: working first (by speed), then failed
    _speed_data.sort(key=lambda x: (0 if x[1]['working'] > 0 else 1, x[2]))

    for provider, r, best_spd in _speed_data:
        w, f = r["working"], r["failed"]
        icon = GREEN + "✓" + RESET if w > 0 else RED + "✗" + RESET
        spd_str = f"{best_spd:.1f}s" if best_spd < 999 else "N/A"
        print(f"  {icon}  {provider:12s}  {w} çalışıyor  /  {f} hatalı  |  en hızlı: {spd_str}")
    print(f"{BOLD}══════════════════════════════════════════════════════{RESET}\n")

    total_ok = sum(r["working"] > 0 for r in results.values())
    if total_ok < 2:
        print(f"{YELLOW}⚠️  Az sayıda çalışan provider! Batch editin başarısız olma riski yüksek.{RESET}\n")
    else:
        print(f"{GREEN}✅ Sistem hazır. batch_edit.py ile 'ham videolar' klasörünü editleyebilirsin.{RESET}\n")


if __name__ == "__main__":
    main()
