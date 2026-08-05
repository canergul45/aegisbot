# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""Quick test: all 7 OpenRouter keys x top model"""
import json, time, base64, subprocess, urllib.request, urllib.error, os
from pathlib import Path

CLIP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark_clip.mp4")

# Extract 2 tiny frames
probe = subprocess.run(
    ['ffprobe','-v','quiet','-show_entries','format=duration','-of','json', CLIP],
    capture_output=True, text=True
)
dur = float(json.loads(probe.stdout)['format']['duration'])
frames = []
for i in range(2):
    ts = dur / 3 * (i + 1)
    fp = f'_qtest_{i}.jpg'
    subprocess.run([
        'ffmpeg','-y','-ss',f'{ts:.2f}','-i', CLIP,
        '-frames:v','1','-vf','scale=320:-2','-q:v','8',
        fp,'-loglevel','quiet'
    ], check=True)
    with open(fp, 'rb') as f:
        frames.append(base64.b64encode(f.read()).decode())
    os.remove(fp)

def _read_env_file(path: Path) -> dict:
    data = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


workspace = Path(__file__).resolve().parents[1]
project_env = _read_env_file(workspace / ".env")
vault_env = _read_env_file(workspace.parent / "SECURE_VAULT_DO_NOT_PUSH.env")


def _env_value(name: str, default: str = "") -> str:
    return os.getenv(name) or project_env.get(name) or vault_env.get(name) or default


keys = [v.strip() for v in _env_value("OPENROUTER_API_KEYS", "").split(",") if v.strip()]
if not keys:
    one_key = _env_value("OPENROUTER_API_KEY", "")
    if one_key:
        keys = [one_key]
if not keys:
    raise SystemExit("No OpenRouter keys found. Set OPENROUTER_API_KEYS or OPENROUTER_API_KEY in secure vault.")

model = "qwen/qwen3-vl-30b-a3b-thinking"
url = "https://openrouter.ai/api/v1/chat/completions"
prompt = 'Describe this video in 1 sentence. Return JSON: {"status":"ok","desc":"..."}'

content = [{"type": "text", "text": f"{len(frames)} frames from 5s video."}]
for b in frames:
    content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}})
content.append({"type": "text", "text": prompt})

print("OPENROUTER 7-KEY QUICK TEST")
print("=" * 60)
print(f"Model: {model}")
print(f"Frames: {len(frames)} x 320px\n")

ok_count = 0
for idx, key in enumerate(keys):
    label = f"key{idx+1}"
    short = key[:12] + "..." + key[-4:]
    
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": 128,
        "temperature": 0.1,
    }).encode()
    
    req = urllib.request.Request(url, data=payload, method='POST')
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Content-Type", "application/json")
    req.add_header("HTTP-Referer", "https://github.com/viral-editor")
    req.add_header("X-Title", "ViralAutoEditor")
    
    t0 = time.time()
    try:
        resp = urllib.request.urlopen(req, timeout=20)
        raw = json.loads(resp.read().decode())
        lat = (time.time() - t0) * 1000
        text = raw.get('choices', [{}])[0].get('message', {}).get('content', '')[:60]
        
        # Check credits
        usage = raw.get('usage', {})
        print(f"  OK  [{label}] {short}  {lat:6.0f}ms  tokens={usage.get('total_tokens','?')}")
        ok_count += 1
    except urllib.error.HTTPError as e:
        lat = (time.time() - t0) * 1000
        body = e.read().decode()[:80]
        print(f"  ERR [{label}] {short}  {lat:6.0f}ms  HTTP {e.code}: {body[:50]}")
    except Exception as e:
        lat = (time.time() - t0) * 1000
        print(f"  ERR [{label}] {short}  {lat:6.0f}ms  {str(e)[:50]}")

print(f"\nSONUC: {ok_count}/{len(keys)} key calisiyor")

# Also check each key's credit balance
print("\nKREDI DURUMU:")
for idx, key in enumerate(keys):
    try:
        req = urllib.request.Request("https://openrouter.ai/api/v1/auth/key")
        req.add_header("Authorization", f"Bearer {key}")
        resp = urllib.request.urlopen(req, timeout=10)
        data = json.loads(resp.read().decode()).get('data', {})
        usage = data.get('usage', 0)
        limit = data.get('limit', 'unlimited')
        free = data.get('is_free_tier', False)
        print(f"  key{idx+1}: usage=${usage:.6f}  limit={limit}  free_tier={free}")
    except Exception as e:
        print(f"  key{idx+1}: {str(e)[:50]}")
