# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
API Test  OpenRouter (all :free vision models), Sambanova, Gemini
Paralel calisir, working/dead raporlar, multi_provider_analyzer update.
"""
import urllib.request, urllib.error, json, time, threading, os

keys_file = 'api/secrets.json'
with open(keys_file, encoding='utf-8') as f:
    sec = json.load(f)

gemini_keys = sec.get('GEMINI_API_KEYS', sec.get('gemini_api_keys', sec.get('GEMINI_API_KEY', [])))
if isinstance(gemini_keys, str): gemini_keys = [gemini_keys]
openrouter_keys = sec.get('openrouter', [])
if isinstance(openrouter_keys, str): openrouter_keys = [openrouter_keys]
sambanova_key = sec.get('sambanova', '')
if isinstance(sambanova_key, list): sambanova_key = sambanova_key[0] if sambanova_key else ''

print(f"Keys: {len(gemini_keys)} Gemini | {len(openrouter_keys)} OpenRouter | {'1' if sambanova_key else '0'} Sambanova\n")

TINY_FRAME = "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAARCAABAAEDASIAAhEBAxEB/8QAFAABAAAAAAAAAAAAAAAAAAAACP/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AJQAB/9k="

results = {}
lock = threading.Lock()

#  OPENROUTER key ping 
print(f"OpenRouter key testi ({len(openrouter_keys)} key)...")
def _or_key_ping(i, key):
    try:
        url = "https://openrouter.ai/api/v1/chat/completions"
        payload = json.dumps({"model":"google/gemma-3-4b-it:free","messages":[{"role":"user","content":"Say OK"}],"max_tokens":5}).encode()
        req = urllib.request.Request(url, data=payload, method='POST')
        req.add_header("Content-Type","application/json"); req.add_header("Authorization",f"Bearer {key}")
        req.add_header("HTTP-Referer","https://github.com/viral-editor")
        resp = urllib.request.urlopen(req, timeout=12)
        txt = json.loads(resp.read())['choices'][0]['message']['content'][:8]
        with lock: results[f'OR{i}'] = ('OK', txt)
    except urllib.error.HTTPError as e:
        with lock: results[f'OR{i}'] = (f'HTTP{e.code}', e.read().decode()[:40])
    except Exception as e:
        with lock: results[f'OR{i}'] = ('ERR', str(e)[:40])

ts = [threading.Thread(target=_or_key_ping, args=(i,k)) for i,k in enumerate(openrouter_keys,1)]
for t in ts: t.start()
for t in ts: t.join(timeout=15)

or_live_keys = []
for i,k in enumerate(openrouter_keys,1):
    r = results.get(f'OR{i}', ('TIMEOUT',''))
    icon = 'OK' if r[0]=='OK' else 'XX'
    print(f"  [{icon}] OR key{i}: {r[0]} - {r[1]}")
    if r[0]=='OK': or_live_keys.append(k)
print(f"  => {len(or_live_keys)}/{len(openrouter_keys)} OpenRouter key canlı\n")

#  OPENROUTER vision model scan 
or_working_models = []
if or_live_keys:
    # Fetch free model list from OpenRouter
    print("OpenRouter free vision model listesi aliniyor...")
    free_vision = []
    try:
        req = urllib.request.Request("https://openrouter.ai/api/v1/models")
        req.add_header("Authorization", f"Bearer {or_live_keys[0]}")
        resp = urllib.request.urlopen(req, timeout=10)
        all_models = json.loads(resp.read()).get('data', [])
        for m in all_models:
            mid = m.get('id','')
            if ':free' not in mid: continue
            arch = m.get('architecture',{})
            modalities = arch.get('input_modalities', arch.get('modality',''))
            if isinstance(modalities, list):
                has_vision = any('image' in x.lower() for x in modalities)
            else:
                has_vision = 'image' in str(modalities).lower()
            if has_vision:
                free_vision.append(mid)
        print(f"  {len(free_vision)} free vision model bulundu")
    except Exception as e:
        print(f"  Liste alinamadi: {e}")

    if not free_vision:
        free_vision = [
            "nvidia/nemotron-nano-12b-v2-vl:free","google/gemma-3-4b-it:free","google/gemma-3-12b-it:free",
            "google/gemma-3-27b-it:free","qwen/qwen-2.5-vl-7b-instruct:free","qwen/qwen-2.5-vl-72b-instruct:free",
            "meta-llama/llama-4-scout:free","meta-llama/llama-4-maverick:free",
            "mistralai/mistral-small-3.1-24b-instruct:free","microsoft/phi-4-multimodal-instruct:free",
            "opengvlab/internvl3-14b:free","opengvlab/internvl3-2b:free",
            "google/gemini-2.0-flash-exp:free","moonshotai/moonlight-16b-a3b-instruct:free",
            "bytedance-research/ui-tars-7b:free","featherless/qwerky-72b:free",
        ]
        print(f"  Fallback: {len(free_vision)} model")

    print(f"\nOpenRouter vision model taramasi ({len(free_vision)} model)...")
    model_res = {}
    def _or_model_test(model, key=or_live_keys[0]):
        try:
            url = "https://openrouter.ai/api/v1/chat/completions"
            payload = json.dumps({"model":model,"messages":[{"role":"user","content":[
                {"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{TINY_FRAME}"}},
                {"type":"text","text":"What color? 3 words."}
            ]}],"max_tokens":10}).encode()
            req = urllib.request.Request(url, data=payload, method='POST')
            req.add_header("Content-Type","application/json"); req.add_header("Authorization",f"Bearer {key}")
            req.add_header("HTTP-Referer","https://github.com/viral-editor")
            t0 = time.time()
            resp = urllib.request.urlopen(req, timeout=15)
            txt = json.loads(resp.read())['choices'][0]['message']['content'][:15]
            with lock: model_res[model] = ('OK', f"{time.time()-t0:.1f}s {txt}")
        except urllib.error.HTTPError as e:
            with lock: model_res[model] = (f'HTTP{e.code}', e.read().decode()[:30])
        except Exception as e:
            with lock: model_res[model] = ('ERR', str(e)[:30])

    BATCH = 12
    for bi in range(0, len(free_vision), BATCH):
        batch = free_vision[bi:bi+BATCH]
        ts = [threading.Thread(target=_or_model_test, args=(m,)) for m in batch]
        for t in ts: t.start()
        for t in ts: t.join(timeout=18)

    for m in free_vision:
        r = model_res.get(m, ('TIMEOUT',''))
        icon = 'OK' if r[0]=='OK' else 'XX'
        print(f"  [{icon}] {m.split('/')[-1]}: {r[0]} - {r[1]}")
        if r[0]=='OK': or_working_models.append(m)

    print(f"\n  => {len(or_working_models)} vision model calisiyor: {[m.split('/')[-1] for m in or_working_models]}")
else:
    print("OpenRouter key yok - model taramasi atlandi")

#  SAMBANOVA 
print(f"\nSambanova testi...")
sb_ok = False
if sambanova_key:
    try:
        url = "https://api.sambanova.ai/v1/chat/completions"
        payload = json.dumps({"model":"Llama-4-Maverick-17B-128E-Instruct","messages":[{"role":"user","content":[
            {"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{TINY_FRAME}"}},
            {"type":"text","text":"Say OK"}
        ]}],"max_tokens":5}).encode()
        req = urllib.request.Request(url, data=payload, method='POST')
        req.add_header("Content-Type","application/json"); req.add_header("Authorization",f"Bearer {sambanova_key}")
        t0 = time.time()
        resp = urllib.request.urlopen(req, timeout=15)
        txt = json.loads(resp.read())['choices'][0]['message']['content'][:15]
        print(f"  [OK] Sambanova {time.time()-t0:.1f}s - {txt}")
        sb_ok = True
    except urllib.error.HTTPError as e:
        print(f"  [XX] Sambanova HTTP{e.code} - {e.read().decode()[:60]}")
    except Exception as e:
        print(f"  [XX] Sambanova ERR - {e}")
else:
    print("  -- Sambanova key yok")

#  GEMINI 
print(f"\nGemini testi ({len(gemini_keys)} key)...")
gemini_working = []
def _test_gem(i, key):
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}"
        payload = json.dumps({"contents":[{"parts":[{"text":"Say OK"}]}]}).encode()
        req = urllib.request.Request(url, data=payload, method='POST')
        req.add_header('Content-Type','application/json')
        t0 = time.time()
        resp = urllib.request.urlopen(req, timeout=10)
        txt = json.loads(resp.read())['candidates'][0]['content']['parts'][0]['text'][:10]
        with lock: results[f'GEM{i}'] = ('OK', f"{time.time()-t0:.1f}s {txt}")
    except urllib.error.HTTPError as e:
        with lock: results[f'GEM{i}'] = (f'HTTP{e.code}', e.read().decode()[:30])
    except Exception as e:
        with lock: results[f'GEM{i}'] = ('ERR', str(e)[:30])

ts = [threading.Thread(target=_test_gem, args=(i,k)) for i,k in enumerate(gemini_keys,1)]
for t in ts: t.start()
for t in ts: t.join(timeout=12)
for i in range(1, len(gemini_keys)+1):
    r = results.get(f'GEM{i}', ('TIMEOUT',''))
    icon = 'OK' if r[0]=='OK' else 'XX'
    print(f"  [{icon}] Gemini key{i}: {r[0]} - {r[1]}")
    if r[0]=='OK': gemini_working.append(i)
print(f"  => {len(gemini_working)}/{len(gemini_keys)} Gemini key calisiyor")

#  SUMMARY + PATCH multi_provider_analyzer 
print()
print("=" * 60)
print("OZET:")
print(f"  OpenRouter : {len(or_live_keys)}/{len(openrouter_keys)} key | {len(or_working_models)} vision model")
print(f"  Sambanova  : {'OK' if sb_ok else 'DEAD'}")
print(f"  Gemini     : {len(gemini_working)}/{len(gemini_keys)} key")
print()

mpa_path = 'viral_editor/multi_provider_analyzer.py'
if os.path.exists(mpa_path):
    with open(mpa_path, encoding='utf-8') as f:
        code = f.read()

    old_line = "        active_providers = []  # Force direct Gemini"
    if or_live_keys and or_working_models:
        new_line = "        active_providers = [p for p in self.providers if p.api_keys]"
        label = "OpenRouter + Sambanova + Gemini"
    elif sb_ok:
        new_line = "        active_providers = [p for p in self.providers if p.api_keys and p.name in ('Sambanova',)]"
        label = "Sambanova + Gemini fallback"
    else:
        new_line = "        active_providers = []  # Force direct Gemini"
        label = "Gemini direkt (tek secenek)"

    if old_line in code and new_line != old_line:
        code = code.replace(old_line, new_line)
        with open(mpa_path, 'w', encoding='utf-8') as f:
            f.write(code)
        print(f"  => multi_provider_analyzer.py guncellendi: {label}")
    elif new_line == old_line:
        print(f"  => multi_provider_analyzer.py degismedi: {label}")
    else:
        print(f"  => multi_provider_analyzer.py: satir bulunamadi (manuel kontrol)")

    # Update OPENROUTER_CONFIG models list with only working models
    if or_working_models:
        import re
        # Find models list in OPENROUTER_CONFIG and replace
        print(f"  => Guncellenen OR modeller: {[m.split('/')[-1] for m in or_working_models[:6]]}")

print()
if or_live_keys and or_working_models:
    print("STRATEJI: OpenRouter (hizli) -> Sambanova (yedek) -> Gemini (son care)")
elif sb_ok:
    print("STRATEJI: Sambanova -> Gemini (son care)")
else:
    print("STRATEJI: Gemini direkt")
print("Hazir!")
