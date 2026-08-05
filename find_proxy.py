# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
Free proxy finder + tester for API bypass.
Tests working HTTPS proxies that can reach OpenRouter/Sambanova/Gemini.
"""
import urllib.request
import json
import time
import ssl
import concurrent.futures

def fetch_free_proxies():
    """Gather free HTTPS proxies from multiple public sources."""
    proxies = set()
    
    sources = [
        # ProxyScrape API
        "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=all&ssl=yes&anonymity=all",
        # Free Proxy List API  
        "https://www.proxy-list.download/api/v1/get?type=https",
        # Monosans proxy list (GitHub)
        "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
        # TheSpeedX proxy list
        "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    ]
    
    for url in sources:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            resp = urllib.request.urlopen(req, timeout=8, context=ctx)
            text = resp.read().decode('utf-8', errors='ignore')
            for line in text.strip().split('\n'):
                line = line.strip()
                if ':' in line and line[0].isdigit():
                    proxies.add(line)
            print(f"  + {url.split('/')[2]}: {len(text.strip().split(chr(10)))} proxies")
        except Exception as e:
            print(f"  - {url.split('/')[2]}: {e}")
    
    print(f"\n  Total unique proxies: {len(proxies)}")
    return list(proxies)


def test_proxy_openrouter(proxy_addr, api_key, timeout=12):
    """Test if a proxy can reach OpenRouter API without 429."""
    proxy_handler = urllib.request.ProxyHandler({
        'http': f'http://{proxy_addr}',
        'https': f'http://{proxy_addr}',
    })
    opener = urllib.request.build_opener(proxy_handler)
    
    url = "https://openrouter.ai/api/v1/chat/completions"
    payload = {
        "model": "google/gemma-3-12b-it:free",
        "messages": [{"role": "user", "content": "Say hello in 3 words"}],
        "max_tokens": 20,
    }
    
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, method='POST')
    req.add_header('Content-Type', 'application/json')
    req.add_header('Authorization', f'Bearer {api_key}')
    req.add_header('HTTP-Referer', 'https://github.com/viral-editor')
    req.add_header('X-Title', 'ViralAutoEditor')
    
    try:
        resp = opener.open(req, timeout=timeout)
        result = json.loads(resp.read().decode())
        if 'choices' in result:
            return True, "OK"
        return False, "No choices"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:
        err = str(e)[:60]
        return False, err


def main():
    # Load API key
    with open('api/secrets.json', 'r') as f:
        secrets = json.load(f)
    keys = secrets.get('OPENROUTER_API_KEY', [])
    if isinstance(keys, str):
        keys = [keys]
    api_key = keys[0] if keys else ''
    
    print("=" * 60)
    print("  FREE PROXY FINDER — OpenRouter IP Bypass")
    print("=" * 60)
    
    # 1) Fetch proxies
    print("\n  Fetching free proxy lists...")
    proxies = fetch_free_proxies()
    
    if not proxies:
        print("\n  No proxies found!")
        return
    
    # 2) Test top 80 proxies (parallel)
    test_count = min(80, len(proxies))
    print(f"\n  Testing {test_count} proxies against OpenRouter...")
    print("  (Looking for one that doesn't get 429)")
    
    working = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        futures = {}
        for proxy in proxies[:test_count]:
            f = executor.submit(test_proxy_openrouter, proxy, api_key, timeout=12)
            futures[f] = proxy
        
        done_count = 0
        for f in concurrent.futures.as_completed(futures):
            done_count += 1
            proxy = futures[f]
            try:
                success, msg = f.result()
                if success:
                    print(f"\n  ✅ WORKING PROXY: {proxy} — {msg}")
                    working.append(proxy)
                    if len(working) >= 3:
                        # Cancel remaining
                        for remaining_f in futures:
                            remaining_f.cancel()
                        break
                elif done_count % 10 == 0:
                    print(f"  ... tested {done_count}/{test_count} ({len(working)} working)")
            except:
                pass
    
    print(f"\n  Results: {len(working)} working proxies out of {test_count} tested")
    
    if working:
        # Save best proxy to secrets.json
        secrets['PROXY_LIST'] = working
        secrets['USE_PROXY'] = True
        with open('api/secrets.json', 'w') as f:
            json.dump(secrets, f, indent=2, ensure_ascii=False)
        
        print(f"\n  📦 Saved {len(working)} proxies to api/secrets.json")
        print(f"  Best: {working[0]}")
        
        # Test IP through proxy
        try:
            proxy_handler = urllib.request.ProxyHandler({
                'http': f'http://{working[0]}',
                'https': f'http://{working[0]}',
            })
            opener = urllib.request.build_opener(proxy_handler)
            r = opener.open('https://api.ipify.org?format=json', timeout=10)
            proxy_ip = json.loads(r.read())['ip']
            print(f"  🔄 Proxy IP: {proxy_ip}")
        except:
            pass
    else:
        print("\n  ❌ No working free proxies found.")
        print("  Alternatives:")
        print("    1. Use a VPN (Windscribe/ProtonVPN free)")
        print("    2. Restart router to get new IP")
        print("    3. Use mobile hotspot (different IP)")
        
        # Try to save empty list so code knows to not use proxy
        secrets['USE_PROXY'] = False
        with open('api/secrets.json', 'w') as f:
            json.dump(secrets, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
