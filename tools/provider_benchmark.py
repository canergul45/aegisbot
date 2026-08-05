# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
Provider Benchmark — Otomatik Provider Sıralama Sistemi

Kısa (5sn) test video ile TÜM provider × key × model kombinasyonlarını test eder.
Çalışanları hıza göre sıralar, çalışmayanları sona atar.
Sonuçları tools/benchmark_results.json'a kaydeder.

Kullanım:
    python tools/provider_benchmark.py              # Benchmark çalıştır
    python tools/provider_benchmark.py --apply      # Benchmark + sıralamayı uygula

Programatik:
    from tools.provider_benchmark import run_benchmark, apply_ranking
    results = run_benchmark()
    apply_ranking(results)
"""

import os
import sys
import json
import time
import base64
import subprocess
import urllib.request
import urllib.error
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any

# Workspace root
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BENCHMARK_CLIP = os.path.join(ROOT, "tools", "benchmark_clip.mp4")
RESULTS_PATH = os.path.join(ROOT, "tools", "benchmark_results.json")

# Minimal test prompt — just ask for a tiny JSON to verify the provider works
BENCHMARK_PROMPT = """Analyze this short video clip. Return ONLY a small JSON object:
{
  "status": "ok",
  "description": "1-2 sentence description of what you see",
  "frame_count": <how many frames you received>
}
Return ONLY valid JSON. No markdown, no explanation."""


@dataclass
class BenchmarkResult:
    """Single provider × key × model test result."""
    provider: str
    model: str
    key_index: int
    status: str          # "ok" | "timeout" | "quota" | "auth" | "error" | "parse_fail"
    latency_ms: float    # Response time in milliseconds (0 if failed)
    error_msg: str = ""
    response_preview: str = ""


def _extract_frames(video_path: str, num_frames: int = 3, max_width: int = 480) -> List[str]:
    """Extract a few small frames for the benchmark test."""
    probe = subprocess.run([
        'ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
        '-of', 'json', video_path
    ], capture_output=True, text=True)
    duration = float(json.loads(probe.stdout)['format']['duration'])

    interval = duration / (num_frames + 1)
    timestamps = [interval * (i + 1) for i in range(num_frames)]

    temp_dir = os.path.join(os.path.dirname(video_path), '_bench_frames')
    os.makedirs(temp_dir, exist_ok=True)

    frames = []
    for idx, ts in enumerate(timestamps):
        fp = os.path.join(temp_dir, f'bench_{idx}.jpg')
        subprocess.run([
            'ffmpeg', '-y', '-ss', f'{ts:.2f}', '-i', video_path,
            '-frames:v', '1', '-vf', f'scale={max_width}:-2',
            '-q:v', '6', fp, '-loglevel', 'quiet'
        ], check=True)
        if os.path.exists(fp):
            with open(fp, 'rb') as f:
                frames.append(base64.b64encode(f.read()).decode())
            os.remove(fp)

    try:
        os.rmdir(temp_dir)
    except OSError:
        pass
    return frames


def _test_single(base_url: str, api_key: str, model: str,
                  frames_b64: List[str], extra_headers: Dict[str, str] = None,
                  max_tokens: int = 512, timeout_sec: int = 20) -> BenchmarkResult:
    """Test a single provider × key × model combo."""
    url = f"{base_url.rstrip('/')}/chat/completions"

    content_parts = [
        {"type": "text", "text": f"Below are {len(frames_b64)} frames from a 5-second video."},
    ]
    for b64 in frames_b64:
        content_parts.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
        })
    content_parts.append({"type": "text", "text": BENCHMARK_PROMPT})

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content_parts}],
        "max_tokens": max_tokens,
        "temperature": 0.1,
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    if extra_headers:
        headers.update(extra_headers)

    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, method='POST')
    for k, v in headers.items():
        req.add_header(k, v)

    t0 = time.time()
    try:
        resp = urllib.request.urlopen(req, timeout=timeout_sec)
        raw = json.loads(resp.read().decode())
        latency = (time.time() - t0) * 1000

        text = raw.get('choices', [{}])[0].get('message', {}).get('content', '')
        # Try parse JSON
        text_clean = text.strip()
        if text_clean.startswith('```'):
            text_clean = text_clean.split('\n', 1)[1] if '\n' in text_clean else text_clean[3:]
            if text_clean.endswith('```'):
                text_clean = text_clean[:-3]
            text_clean = text_clean.strip()

        try:
            parsed = json.loads(text_clean)
            if parsed.get('status') == 'ok' or 'description' in parsed:
                return BenchmarkResult(
                    provider="", model=model, key_index=0,
                    status="ok", latency_ms=latency,
                    response_preview=text_clean[:200],
                )
        except json.JSONDecodeError:
            pass

        # Got response but couldn't parse as JSON — still working
        return BenchmarkResult(
            provider="", model=model, key_index=0,
            status="ok", latency_ms=latency,
            response_preview=text_clean[:200],
        )

    except urllib.error.HTTPError as e:
        latency = (time.time() - t0) * 1000
        body = e.read().decode()[:200]
        code = e.code
        if code == 429 or 'RESOURCE_EXHAUSTED' in body:
            return BenchmarkResult(provider="", model=model, key_index=0,
                                    status="quota", latency_ms=latency, error_msg=f"429: {body[:80]}")
        elif code in (401, 403):
            return BenchmarkResult(provider="", model=model, key_index=0,
                                    status="auth", latency_ms=latency, error_msg=f"{code}: {body[:80]}")
        elif code == 402:
            return BenchmarkResult(provider="", model=model, key_index=0,
                                    status="credits", latency_ms=latency, error_msg=f"402: {body[:80]}")
        elif code in (404, 410):
            return BenchmarkResult(provider="", model=model, key_index=0,
                                    status="not_found", latency_ms=latency, error_msg=f"{code}: model not found")
        else:
            return BenchmarkResult(provider="", model=model, key_index=0,
                                    status="error", latency_ms=latency, error_msg=f"HTTP {code}: {body[:80]}")
    except urllib.error.URLError as e:
        latency = (time.time() - t0) * 1000
        return BenchmarkResult(provider="", model=model, key_index=0,
                                status="timeout", latency_ms=latency, error_msg=str(e)[:80])
    except Exception as e:
        latency = (time.time() - t0) * 1000
        return BenchmarkResult(provider="", model=model, key_index=0,
                                status="error", latency_ms=latency, error_msg=str(e)[:80])


def run_benchmark(clip_path: str = None, timeout_sec: int = 20) -> List[BenchmarkResult]:
    """
    Run benchmark on ALL providers × keys × models.
    Returns sorted list: working providers first (by latency), then failed.
    """
    clip = clip_path or BENCHMARK_CLIP
    if not os.path.exists(clip):
        print(f"❌ Benchmark clip bulunamadı: {clip}")
        print("   Oluşturmak için: ffmpeg -y -i <video> -t 5 -c:v libx264 -crf 28 -an tools/benchmark_clip.mp4")
        return []

    print("\n🏁 PROVIDER BENCHMARK")
    print("═" * 60)
    print(f"  📹 Clip: {clip}")

    # Extract frames once
    print("  🎞️  Extracting 3 test frames...")
    frames = _extract_frames(clip, num_frames=3, max_width=480)
    print(f"  ✓ {len(frames)} frames ready\n")

    # Load provider configs
    from viral_editor.multi_provider_analyzer import (
        ALL_PROVIDERS, load_provider_keys_from_json
    )
    load_provider_keys_from_json()

    results: List[BenchmarkResult] = []
    total_tests = 0
    ok_count = 0

    for provider in ALL_PROVIDERS:
        if not provider.api_keys:
            print(f"  ⏭️  {provider.name}: API key yok, atlanıyor")
            continue

        print(f"  🔍 {provider.name} ({len(provider.api_keys)} key × {len(provider.models)} model)")

        for key_idx, api_key in enumerate(provider.api_keys):
            for model in provider.models:
                total_tests += 1
                key_short = api_key[:8] + "..." + api_key[-4:]

                r = _test_single(
                    base_url=provider.base_url,
                    api_key=api_key,
                    model=model,
                    frames_b64=frames,
                    extra_headers=provider.extra_headers,
                    max_tokens=512,
                    timeout_sec=timeout_sec,
                )
                r.provider = provider.name
                r.key_index = key_idx

                status_icon = {
                    "ok": "✅", "quota": "⚠️ ", "auth": "🔒",
                    "credits": "💳", "timeout": "⏰", "not_found": "❓",
                    "error": "❌", "parse_fail": "📛",
                }.get(r.status, "❓")

                if r.status == "ok":
                    ok_count += 1
                    print(f"     {status_icon} {model} [key{key_idx}] → {r.latency_ms:.0f}ms")
                else:
                    print(f"     {status_icon} {model} [key{key_idx}] → {r.status}: {r.error_msg[:50]}")

                results.append(r)

    # Sort: working first (by latency), then failed
    working = sorted([r for r in results if r.status == "ok"], key=lambda x: x.latency_ms)
    failed = [r for r in results if r.status != "ok"]

    sorted_results = working + failed

    # Save results
    save_data = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_tests": total_tests,
        "ok_count": ok_count,
        "results": [asdict(r) for r in sorted_results],
        "ranking": [
            {
                "rank": i + 1,
                "provider": r.provider,
                "model": r.model,
                "key_index": r.key_index,
                "latency_ms": r.latency_ms,
                "status": r.status,
            }
            for i, r in enumerate(sorted_results)
        ],
    }

    os.makedirs(os.path.dirname(RESULTS_PATH), exist_ok=True)
    with open(RESULTS_PATH, 'w', encoding='utf-8') as f:
        json.dump(save_data, f, ensure_ascii=False, indent=2)

    print(f"\n{'═' * 60}")
    print(f"  📊 Sonuç: {ok_count}/{total_tests} başarılı")
    if working:
        print(f"  🏆 En hızlı: {working[0].provider}/{working[0].model} ({working[0].latency_ms:.0f}ms)")
    print(f"  💾 Sonuçlar: {RESULTS_PATH}")

    return sorted_results


def apply_ranking(results: List[BenchmarkResult] = None):
    """
    Benchmark sonuçlarına göre multi_provider_analyzer.py'deki
    ALL_PROVIDERS sırasını ve model listelerini günceller.

    Çalışan provider'lar öne, çalışmayanlar sona gider.
    Her provider'ın model listesi de latency'ye göre sıralanır.
    """
    if results is None:
        # Load from saved file
        if not os.path.exists(RESULTS_PATH):
            print("❌ Benchmark sonucu yok. Önce benchmark çalıştırın.")
            return
        with open(RESULTS_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        # Rebuild results
        results = []
        for r in data.get('results', []):
            results.append(BenchmarkResult(**{k: v for k, v in r.items()}))

    from viral_editor.multi_provider_analyzer import ALL_PROVIDERS

    # Group results by provider
    provider_best: Dict[str, float] = {}  # provider_name → best latency
    provider_model_order: Dict[str, List[str]] = {}  # provider_name → [models by latency]

    for r in results:
        if r.status == "ok":
            if r.provider not in provider_best or r.latency_ms < provider_best[r.provider]:
                provider_best[r.provider] = r.latency_ms
            if r.provider not in provider_model_order:
                provider_model_order[r.provider] = []
            if r.model not in provider_model_order[r.provider]:
                provider_model_order[r.provider].append(r.model)

    # Sort ALL_PROVIDERS: working first (by best latency), failed last
    working_providers = []
    failed_providers = []

    for p in ALL_PROVIDERS:
        if p.name in provider_best:
            working_providers.append((provider_best[p.name], p))
        else:
            failed_providers.append(p)

    working_providers.sort(key=lambda x: x[0])

    # Rebuild the list
    new_order = [p for _, p in working_providers] + failed_providers

    # Update ALL_PROVIDERS in-place
    ALL_PROVIDERS.clear()
    ALL_PROVIDERS.extend(new_order)

    # Reorder models within each provider
    for p in ALL_PROVIDERS:
        if p.name in provider_model_order:
            working_models = provider_model_order[p.name]
            # Keep non-working models at the end
            other_models = [m for m in p.models if m not in working_models]
            p.models = working_models + other_models

    print("\n🔄 Provider sıralaması güncellendi:")
    for i, p in enumerate(ALL_PROVIDERS):
        status = "✅" if p.name in provider_best else "❌"
        latency = f" ({provider_best[p.name]:.0f}ms)" if p.name in provider_best else ""
        print(f"  {i+1}. {status} {p.name}{latency}")
        for j, m in enumerate(p.models):
            marker = "→" if m in provider_model_order.get(p.name, []) else "✗"
            print(f"     {marker} {m}")


def get_best_provider_order() -> List[str]:
    """Return provider names in benchmark order (best first)."""
    if not os.path.exists(RESULTS_PATH):
        return []
    with open(RESULTS_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)
    seen = []
    for r in data.get('ranking', []):
        if r['status'] == 'ok' and r['provider'] not in seen:
            seen.append(r['provider'])
    return seen


# ═══════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description="Provider Benchmark")
    parser.add_argument('--apply', action='store_true',
                        help='Benchmark + sıralamayı otomatik uygula')
    parser.add_argument('--timeout', type=int, default=20,
                        help='Timeout per test (seconds, default: 20)')
    parser.add_argument('--clip', type=str, default=None,
                        help='Custom benchmark clip path')
    args = parser.parse_args()

    results = run_benchmark(clip_path=args.clip, timeout_sec=args.timeout)

    if args.apply and results:
        apply_ranking(results)
