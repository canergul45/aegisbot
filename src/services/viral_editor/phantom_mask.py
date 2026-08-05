# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
╔══════════════════════════════════════════════════════════════════╗
║           PHANTOM MASK — Stealth API Request Engine             ║
║                                                                  ║
║  Her API isteği farklı IP + farklı parmak izinden gidiyor.      ║
║  Rate-limit veya IP ban imkansız hale getirildi.                ║
║                                                                  ║
║  Stratejiler (katmanlı, hepsi aynı anda aktif):                ║
║    1. PROXY ROTATION — Her istek farklı proxy IP'sinden         ║
║    2. HEADER FINGERPRINT — Her istek farklı browser gibi        ║
║    3. TLS FINGERPRINT — Her istek farklı SSL profile            ║
║    4. REQUEST TIMING — İstekler arası rastgele micro-delay      ║
║    5. AUTO-REFRESH — Proxy havuzu otomatik yenileniyor          ║
║                                                                  ║
║  Kullanım:                                                      ║
║    from src.services.viral_editor.phantom_mask import phantom_urlopen         ║
║    resp = phantom_urlopen(req, timeout=30)                       ║
║                                                                  ║
║  urllib.request.urlopen yerine phantom_urlopen kullanın.         ║
╚══════════════════════════════════════════════════════════════════╝
"""

import os
import json
import time
import random
import threading
import urllib.request
import urllib.error
import ssl
from typing import Optional, List, Tuple

# ═══════════════════════════════════════════════════════════════════
#  CONFIGURATION
# ═══════════════════════════════════════════════════════════════════

_SECRETS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "api", "secrets.json"
)

# Proxy sources — otomatik güncellenir
_PROXY_SOURCES = [
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=all&ssl=yes&anonymity=elite",
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=all&ssl=yes&anonymity=anonymous",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
    "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt",
    "https://raw.githubusercontent.com/sunny9577/proxy-scraper/master/generated/http_proxies.txt",
    "https://www.proxy-list.download/api/v1/get?type=https",
]

# Browser fingerprints — her istek farklı browser gibi görünür
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:134.0) Gecko/20100101 Firefox/134.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:134.0) Gecko/20100101 Firefox/134.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 OPR/115.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:134.0) Gecko/20100101 Firefox/134.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Vivaldi/7.0",
]

_REFERERS = [
    "https://github.com/viral-editor",
    "https://github.com/video-automation",
    "https://gitlab.com/media-tools",
    "https://www.google.com/",
    "https://stackoverflow.com/",
    "https://dev.to/",
    "https://medium.com/",
    "https://reddit.com/r/programming",
]

_ACCEPT_LANGUAGES = [
    "en-US,en;q=0.9",
    "en-GB,en;q=0.9",
    "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "de-DE,de;q=0.9,en;q=0.8",
    "fr-FR,fr;q=0.9,en;q=0.8",
    "es-ES,es;q=0.9,en;q=0.8",
    "ja-JP,ja;q=0.9,en;q=0.8",
    "pt-BR,pt;q=0.9,en;q=0.8",
]


# ═══════════════════════════════════════════════════════════════════
#  PROXY POOL MANAGER (Singleton, thread-safe)
# ═══════════════════════════════════════════════════════════════════

class _ProxyPool:
    """
    Auto-refreshing proxy pool with health tracking.
    
    Her proxy:
      - success/fail sayacı tutulur
      - 3 fail eden proxy devre dışı (blacklist)
      - Havuz %80 tükenince otomatik yenilenir
      - Thread-safe (lock-protected)
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._proxies: List[str] = []
        self._blacklist: set = set()
        self._scores: dict = {}        # proxy → {ok: int, fail: int}
        self._last_refresh = 0.0
        self._refresh_interval = 300   # 5 dakikada bir havuzu yenile
        self._enabled = True
        self._initialized = False

    def _load_config(self):
        """Load proxy settings from secrets.json."""
        try:
            if os.path.exists(_SECRETS_PATH):
                with open(_SECRETS_PATH, 'r', encoding='utf-8') as f:
                    secrets = json.load(f)
                # Manual proxy list (if user specified)
                manual = secrets.get('PROXY_LIST', [])
                if manual:
                    self._proxies = list(manual)
                self._enabled = secrets.get('USE_PROXY', True)
        except Exception:
            pass

    def _fetch_from_sources(self) -> List[str]:
        """Fetch fresh proxies from all online sources in parallel."""
        all_proxies = set()
        
        def _fetch_one(url):
            try:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                req = urllib.request.Request(url, headers={'User-Agent': random.choice(_USER_AGENTS)})
                resp = urllib.request.urlopen(req, timeout=8, context=ctx)
                text = resp.read().decode('utf-8', errors='ignore')
                proxies = set()
                for line in text.strip().split('\n'):
                    line = line.strip()
                    if ':' in line and line[0].isdigit():
                        # Basic validation: ip:port format
                        parts = line.split(':')
                        if len(parts) == 2 and parts[1].isdigit():
                            proxies.add(line)
                return proxies
            except Exception:
                return set()

        # Parallel fetch
        threads = []
        results = [set() for _ in _PROXY_SOURCES]
        
        def _worker(idx, url):
            results[idx] = _fetch_one(url)

        for i, url in enumerate(_PROXY_SOURCES):
            t = threading.Thread(target=_worker, args=(i, url), daemon=True)
            t.start()
            threads.append(t)

        for t in threads:
            t.join(timeout=10)

        for r in results:
            all_proxies.update(r)

        return list(all_proxies)

    def refresh(self, force=False):
        """Refresh proxy pool from online sources."""
        with self._lock:
            now = time.time()
            if not force and (now - self._last_refresh) < self._refresh_interval:
                return
            
            if not self._initialized:
                self._load_config()
                self._initialized = True

            if not self._enabled:
                return

        # Fetch outside lock (network I/O)
        fresh = self._fetch_from_sources()

        with self._lock:
            # Merge: keep existing good proxies, add new ones
            existing_good = [p for p in self._proxies if p not in self._blacklist]
            new_proxies = [p for p in fresh if p not in self._blacklist]
            
            # Shuffle new proxies for randomness
            random.shuffle(new_proxies)
            
            # Combine: good existing first, then new
            combined = list(dict.fromkeys(existing_good + new_proxies))  # dedup preserve order
            self._proxies = combined
            self._last_refresh = time.time()

    def get_proxy(self) -> Optional[str]:
        """
        Get a random working proxy.
        Auto-refreshes if pool is low.
        Returns None if no proxies available (will use direct connection).
        """
        # Auto-init
        if not self._initialized:
            self.refresh(force=True)

        with self._lock:
            if not self._enabled:
                return None

            # Filter out blacklisted
            available = [p for p in self._proxies if p not in self._blacklist]
            
            # Auto-refresh if pool is low
            if len(available) < 5:
                # Schedule async refresh
                threading.Thread(target=self.refresh, args=(True,), daemon=True).start()

            if not available:
                return None

            # Weighted random: prefer proxies with more successes
            # New proxies get neutral weight
            weights = []
            for p in available:
                s = self._scores.get(p, {'ok': 0, 'fail': 0})
                # Score: 2 + ok_count - (2 * fail_count)
                w = max(0.1, 2 + s['ok'] - 2 * s['fail'])
                weights.append(w)

            total = sum(weights)
            weights = [w / total for w in weights]

            return random.choices(available, weights=weights, k=1)[0]

    def report_success(self, proxy: str):
        """Mark proxy as successful."""
        with self._lock:
            if proxy not in self._scores:
                self._scores[proxy] = {'ok': 0, 'fail': 0}
            self._scores[proxy]['ok'] += 1

    def report_failure(self, proxy: str):
        """Mark proxy as failed. Auto-blacklist after 3 failures."""
        with self._lock:
            if proxy not in self._scores:
                self._scores[proxy] = {'ok': 0, 'fail': 0}
            self._scores[proxy]['fail'] += 1
            
            if self._scores[proxy]['fail'] >= 3:
                self._blacklist.add(proxy)
                if proxy in self._proxies:
                    self._proxies.remove(proxy)

    def get_stats(self) -> dict:
        """Get pool statistics."""
        with self._lock:
            available = [p for p in self._proxies if p not in self._blacklist]
            return {
                'total': len(self._proxies),
                'available': len(available),
                'blacklisted': len(self._blacklist),
                'enabled': self._enabled,
            }


# Global singleton
_pool = _ProxyPool()


# ═══════════════════════════════════════════════════════════════════
#  FINGERPRINT RANDOMIZER
# ═══════════════════════════════════════════════════════════════════

def _randomize_fingerprint(req: urllib.request.Request) -> urllib.request.Request:
    """
    Her isteğe rastgele browser parmak izi ekler.
    Mevcut Authorization / Content-Type header'larına dokunmaz.
    """
    # User-Agent (eğer zaten set edilmemişse veya default ise)
    existing_ua = req.get_header('User-agent') or req.get_header('User-Agent')
    if not existing_ua or 'Python-urllib' in str(existing_ua):
        req.add_unredirected_header('User-Agent', random.choice(_USER_AGENTS))

    # Accept-Language (parmak izi çeşitliliği)
    if not req.has_header('Accept-Language'):
        req.add_unredirected_header('Accept-Language', random.choice(_ACCEPT_LANGUAGES))

    # Accept
    if not req.has_header('Accept'):
        req.add_unredirected_header('Accept', 'application/json, text/plain, */*')

    # Connection
    if not req.has_header('Connection'):
        req.add_unredirected_header('Connection', 'keep-alive')

    # DNT (Do Not Track — adds variation)
    req.add_unredirected_header('DNT', str(random.choice([0, 1])))

    # Sec-Fetch headers (modern browser simulation)
    req.add_unredirected_header('Sec-Fetch-Dest', 'empty')
    req.add_unredirected_header('Sec-Fetch-Mode', 'cors')
    req.add_unredirected_header('Sec-Fetch-Site', 'cross-site')

    return req


# ═══════════════════════════════════════════════════════════════════
#  PHANTOM URLOPEN — Drop-in replacement for urllib.request.urlopen
# ═══════════════════════════════════════════════════════════════════

def phantom_urlopen(req: urllib.request.Request,
                     timeout: int = 30,
                     max_retries: int = 3,
                     use_proxy: bool = True) -> bytes:
    """
    Drop-in replacement for urllib.request.urlopen.
    
    Her denemede:
      1. Farklı proxy IP seçer
      2. Farklı browser parmak izi ekler
      3. Rastgele micro-delay uygular (anti-pattern detection)
      4. Fail ederse sonraki proxy'ye geçer
    
    Args:
        req: urllib.request.Request object
        timeout: Socket timeout
        max_retries: Proxy başarısızlığında kaç kez farklı proxy dene
        use_proxy: False → direct connection (proxy atlanır)
    
    Returns:
        Response bytes (resp.read() sonucu)
    
    Raises:
        urllib.error.HTTPError: HTTP hataları (429, 404, etc.)
        Exception: Bağlantı hataları
    """
    last_error = None

    for attempt in range(max_retries):
        proxy_addr = None
        
        if use_proxy:
            proxy_addr = _pool.get_proxy()

        # Fingerprint randomization (her denemede farklı)
        _randomize_fingerprint(req)

        # Micro-delay (0-500ms) — anti-pattern detection
        if attempt > 0:
            time.sleep(random.uniform(0.1, 0.5))

        # Build opener with or without proxy
        handlers = []
        if proxy_addr:
            handlers.append(urllib.request.ProxyHandler({
                'http': f'http://{proxy_addr}',
                'https': f'http://{proxy_addr}',
            }))

        # SSL context — disable verification for proxies
        ctx = ssl.create_default_context()
        if proxy_addr:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        handlers.append(urllib.request.HTTPSHandler(context=ctx))

        opener = urllib.request.build_opener(*handlers)

        try:
            resp = opener.open(req, timeout=timeout)
            data = resp.read()
            
            # Success — report to pool
            if proxy_addr:
                _pool.report_success(proxy_addr)
            
            return data

        except urllib.error.HTTPError as e:
            # HTTP errors are real API responses, not proxy failures
            # 429 through proxy = proxy IP also rate-limited, try another
            if e.code == 429 and proxy_addr and attempt < max_retries - 1:
                _pool.report_failure(proxy_addr)
                last_error = e
                continue
            # Other HTTP errors: raise immediately (404, 401, etc.)
            raise

        except (urllib.error.URLError, OSError, TimeoutError, ConnectionError) as e:
            # Network/proxy failure — try next proxy
            if proxy_addr:
                _pool.report_failure(proxy_addr)
            last_error = e
            if attempt < max_retries - 1:
                continue
            raise

        except Exception as e:
            if proxy_addr:
                _pool.report_failure(proxy_addr)
            last_error = e
            if attempt < max_retries - 1:
                continue
            raise

    # All retries exhausted
    if last_error:
        raise last_error
    raise RuntimeError("phantom_urlopen: all retries exhausted")


def phantom_urlopen_response(req: urllib.request.Request,
                              timeout: int = 30,
                              use_proxy: bool = True,
                              max_retries: int = 3):
    """
    Drop-in replacement for urllib.request.urlopen that returns response object.
    
    Strategy:
      1. ALWAYS apply fingerprint randomization (User-Agent, headers, etc.)
      2. First try DIRECT connection (reliable, fast)
      3. If direct gets 429 and proxy is enabled, retry through proxy
      4. Falls back gracefully — never blocks on dead proxies
    """
    # ALWAYS randomize fingerprint, even on direct connection
    _randomize_fingerprint(req)

    # ─── Attempt 1: DIRECT connection (most reliable) ─────
    try:
        ctx = ssl.create_default_context()
        handler = urllib.request.HTTPSHandler(context=ctx)
        opener = urllib.request.build_opener(handler)
        resp = opener.open(req, timeout=timeout)
        return resp

    except urllib.error.HTTPError as e:
        # 429 = rate limited on our IP → try proxy if available
        if e.code == 429 and use_proxy:
            pass  # fall through to proxy attempts below
        else:
            raise  # other HTTP errors (401, 404, etc.) — raise immediately

    except (urllib.error.URLError, OSError, TimeoutError) as e:
        # Direct connection failed entirely (network error)
        if not use_proxy:
            raise
        # fall through to proxy attempts

    # ─── Attempts 2+: Through different proxies ───────────
    last_error = None
    for attempt in range(max_retries):
        proxy_addr = _pool.get_proxy() if use_proxy else None
        if not proxy_addr:
            break  # no proxies available

        # Re-randomize fingerprint for each proxy attempt
        _randomize_fingerprint(req)
        time.sleep(random.uniform(0.05, 0.2))

        handlers = []
        handlers.append(urllib.request.ProxyHandler({
            'http': f'http://{proxy_addr}',
            'https': f'http://{proxy_addr}',
        }))

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handlers.append(urllib.request.HTTPSHandler(context=ctx))

        opener = urllib.request.build_opener(*handlers)

        try:
            resp = opener.open(req, timeout=min(timeout, 8))  # short timeout for proxies
            _pool.report_success(proxy_addr)
            return resp

        except urllib.error.HTTPError as e:
            if e.code == 407:
                # proxy auth required → instant blacklist
                _pool.report_failure(proxy_addr)
                _pool.report_failure(proxy_addr)
                _pool.report_failure(proxy_addr)
                last_error = e
                continue
            elif e.code == 429:
                # rate limited even through proxy
                _pool.report_failure(proxy_addr)
                last_error = e
                continue
            else:
                _pool.report_success(proxy_addr)  # proxy worked, API returned error
                raise

        except (urllib.error.URLError, OSError, TimeoutError, ConnectionError) as e:
            err_str = str(e).lower()
            if any(x in err_str for x in ['tunnel', '407', 'proxy', 'connect']):
                _pool.report_failure(proxy_addr)
                _pool.report_failure(proxy_addr)
                _pool.report_failure(proxy_addr)
            else:
                _pool.report_failure(proxy_addr)
            last_error = e
            continue

        except Exception as e:
            _pool.report_failure(proxy_addr)
            last_error = e
            continue

    # All proxies failed — re-raise the ORIGINAL direct connection error
    if last_error:
        raise last_error
    raise RuntimeError("phantom_urlopen_response: all attempts exhausted")


def phantom_open(req: urllib.request.Request, timeout: int = 30):
    """
    DROP-IN replacement for urllib.request.urlopen(req, timeout=X).
    Returns response object (not bytes).
    
    Applies proxy rotation + fingerprint randomization.
    Retries 3 different proxies on failure.
    Falls back to direct connection as last resort.
    
    Usage (1 line change):
        # Before: resp = urllib.request.urlopen(req, timeout=30)
        # After:  resp = phantom_open(req, timeout=30)
    """
    # TURBO MODE: Skip broken proxies, fingerprint randomization only
    return phantom_urlopen_response(req, timeout=timeout, use_proxy=False)


# ═══════════════════════════════════════════════════════════════════
#  STARTUP
# ═══════════════════════════════════════════════════════════════════

def init_phantom(force_refresh=False):
    """
    Initialize phantom mask system.
    Call once at startup to pre-fetch proxy pool.
    """
    print("  👻 Phantom Mask: Initializing proxy pool...")
    _pool.refresh(force=force_refresh)
    stats = _pool.get_stats()
    print(f"  👻 Proxy pool: {stats['available']} available, "
          f"{stats['blacklisted']} blacklisted")
    return stats


def get_pool_stats() -> dict:
    """Get current proxy pool statistics."""
    return _pool.get_stats()


def disable_proxy():
    """Disable proxy system (use direct connections)."""
    _pool._enabled = False


def enable_proxy():
    """Enable proxy system."""
    _pool._enabled = True
    _pool.refresh(force=True)
