# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""AEGIS STUDIO — Minimal Dashboard"""
import sys, os, json, time, re, traceback, datetime, argparse, threading

sys.path.insert(0, os.path.dirname(__file__))

from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.text import Text
from rich import box

from pathlib import Path
WORKSPACE = str(Path(__file__).resolve().parent.parent.parent)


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


_PROJECT_ENV = _read_env_file(Path(WORKSPACE) / ".env")
_VAULT_ENV = _read_env_file(Path(WORKSPACE).parent / "SECURE_VAULT_DO_NOT_PUSH.env")


def _env_value(name: str, default: str) -> str:
    return os.getenv(name) or _PROJECT_ENV.get(name) or _VAULT_ENV.get(name) or default


_FALLBACK_OUTPUT_DIR = r"C:\Users\CAN ERGÜL\OneDrive\Masaüstü\erg studio"

INPUT_DIR  = os.path.join(WORKSPACE, "ham videolar")
OUTPUT_DIR = _env_value("DESKTOP_STUDIO_PATH", _FALLBACK_OUTPUT_DIR)
LOG_DIR    = os.path.join(WORKSPACE, "batch_logs")
DONE_LOG   = os.path.join(LOG_DIR, "completed.json")
MUSIC_PATH = os.path.join(WORKSPACE, "music", "cathedral_of_asphalt.mp3")
WATERMARK  = os.path.join(WORKSPACE, "watermark", "watermark.png")
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

console = Console()

PHASES = [
    ("INIT",     "Başlat"),      ("AI",       "AI Analiz"),
    ("SEO",      "YouTube"),     ("MONET",    "Monetize"),
    ("STEALTH",  "Stealth"),     ("NARR_QC",  "Script QC"),
    ("NARR_TTS", "TTS"),         ("ANALYZE",  "Analiz"),
    ("SCRIPT",   "Altyazı"),     ("COMPOSE",  "Kurgu"),
    ("EFFECTS",  "Efekt"),       ("RENDER",   "Render"),
    ("POST",     "Post"),        ("DELIVER",  "Teslimat"),
]

PHASE_PATTERNS = [
    (r"AI DIRECTOR",      "AI"),      (r"YOUTUBE SEO",      "SEO"),
    (r"MONETIZATION",     "MONET"),   (r"FINGERPRINT",      "STEALTH"),
    (r"NARRATION.*QC",    "NARR_QC"), (r"NARRATION.*TTS",   "NARR_TTS"),
    (r"PHASE 1",          "ANALYZE"), (r"PHASE 2",          "SCRIPT"),
    (r"PHASE 3",          "COMPOSE"), (r"PHASE 4",          "EFFECTS"),
    (r"PHASE 5",          "RENDER"),  (r"PHASE 6",          "POST"),
    (r"FINAL DELIVERY",   "DELIVER"),
]


class Tracker:
    def __init__(self):
        self.current = "INIT"
        self.times = {"INIT": time.time()}
        self.done = []
        self._lock = threading.Lock()

    def feed(self, line: str):
        s = line.strip()
        if not s: return
        for pat, ph in PHASE_PATTERNS:
            if re.search(pat, s, re.I):
                with self._lock:
                    if self.current not in self.done:
                        self.done.append(self.current)
                    self.current = ph
                    self.times[ph] = time.time()
                break

    def elapsed(self, ph: str) -> float:
        if ph not in self.times: return 0.0
        if ph == self.current: return time.time() - self.times[ph]
        idx = self.done.index(ph) if ph in self.done else -1
        if idx >= 0 and idx + 1 < len(self.done):
            nxt = self.done[idx + 1]
            return self.times.get(nxt, time.time()) - self.times[ph]
        return time.time() - self.times[ph]


class Stream:
    def __init__(self, tracker, log_path):
        self._real = sys.stdout
        self._tracker = tracker
        self._log = open(log_path, "w", encoding="utf-8")
        self._buf = ""

    def write(self, d):
        self._log.write(d); self._log.flush()
        self._buf += d
        while "\n" in self._buf:
            ln, self._buf = self._buf.split("\n", 1)
            self._tracker.feed(ln)

    def flush(self): self._log.flush()
    def fileno(self): return self._real.fileno()
    def restore(self): sys.stdout = self._real; self._log.close()


def render(video: str, tracker: Tracker, idx: int, total: int, start: float) -> Table:
    tbl = Table(box=box.SIMPLE, expand=False, show_header=False, padding=(0, 1))
    tbl.add_column("Faz", width=10)
    tbl.add_column("", width=8, justify="center")
    tbl.add_column("", width=6, justify="right")

    for ph, name in PHASES:
        el = tracker.elapsed(ph)
        if ph == tracker.current:
            st = Text("● aktif", style="bold green")
            tm = Text(f"{el:.1f}s", style="yellow")
            nm = Text(name, style="bold white")
        elif ph in tracker.done:
            st = Text("✓", style="green")
            tm = Text(f"{el:.1f}s", style="dim")
            nm = Text(name, style="dim")
        else:
            st = Text("○", style="dim")
            tm = Text("—", style="dim")
            nm = Text(name, style="dim")
        tbl.add_row(nm, st, tm)

    elapsed_total = time.time() - start
    tbl.add_section()
    tbl.add_row(
        Text(f"{video}", style="cyan"),
        Text(f"{idx}/{total}", style="dim"),
        Text(f"{elapsed_total:.0f}s", style="bright_white"),
    )
    return tbl


def _make_config():
    from src.services.viral_editor.auto_editor import EditPreset
    return EditPreset(
        crop_mode='center', enable_zoom=True, zoom_max=1.12,
        color_contrast=1.12, color_saturation=1.18,
        add_subtitles=True, use_karaoke=True, whisper_model='tiny', language='tr',
        enable_hook=False, add_emojis=True, emoji_size=64, max_emoji_overlays=6,
        add_sfx=True, sfx_volume=0.4,
        use_gemini=True, use_narration=True,
        tts_provider='elevenlabs', elevenlabs_voice='eric',
        narration_volume=1.0, original_audio_volume=0.12,
        music_path=MUSIC_PATH, music_volume=0.10,
        watermark_path=WATERMARK,
        output_width=1080, output_height=1920, crf=16, preset='slow',
        enable_stealth=True, enable_fingerprint_evasion=True, enable_capcut_signature=True,
        color_grade_preset='cool_restoration_blue',
        enable_vignette=False, enable_film_grain=False,
        enable_text_overlays=False, enable_hook_text=False,
        enable_monetization_check=True,
        eq_preset='voice_clarity',
        narration_db=-6.0, original_audio_db=-18.0, music_db=-14.0, sfx_db=-14.0,
    )


def _ensure_dirs():
    os.makedirs(INPUT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)

def _load_done():
    if os.path.exists(DONE_LOG):
        try:
            with open(DONE_LOG, encoding="utf-8") as f: return json.load(f)
        except: return {}
    return {}

def _save_done(d):
    with open(DONE_LOG, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2, ensure_ascii=False)

def _find_videos(specific=None):
    if not os.path.isdir(INPUT_DIR): return []
    vids = []
    for e in sorted(os.listdir(INPUT_DIR)):
        if os.path.splitext(e)[1].lower() in VIDEO_EXTS:
            if specific and e != specific: continue
            vids.append(os.path.join(INPUT_DIR, e))
    return vids

def _log_path(vn):
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in vn)
    return os.path.join(LOG_DIR, f"{safe}.log")


def process(vpath, tracker):
    vname = os.path.basename(vpath)
    log = _log_path(vname)
    stem = os.path.splitext(vname)[0]
    out_tmp = os.path.join("output", "final", f"{stem}_edited.mp4")
    os.makedirs(os.path.dirname(out_tmp), exist_ok=True)

    stream = Stream(tracker, log)
    sys.stdout = stream

    try:
        from src.services.viral_editor.auto_editor import ViralAutoEditor
        editor = ViralAutoEditor()
        result = editor.process(input_path=vpath, output_path=out_tmp, config=_make_config())
        if result and os.path.exists(result):
            title = ""
            if editor.gemini_manifest and editor.gemini_manifest.youtube_title:
                title = editor.gemini_manifest.youtube_title
            return True, result, title
        raise FileNotFoundError(f"Output missing: {result}")
    except Exception as e:
        return False, str(e), ""
    finally:
        stream.restore()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video", nargs="?", default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    _ensure_dirs()
    videos = _find_videos(args.video)
    if not videos:
        console.print("[yellow]Video yok[/]")
        return

    done = _load_done() if not args.force else {}
    pending = [v for v in videos if os.path.basename(v) not in done]
    if not pending:
        console.print("[green]Tümü bitti. --force ile zorla.[/]")
        return

    # ══════════════════════════════════════════════════════════════
    #  PREFLIGHT: Tüm API'ları test et, çalışanları hıza göre sırala
    #  Bu adım İLK VIDEO'DAN ÖNCE çalışır — edit sırasında zaman kaybı yok
    # ══════════════════════════════════════════════════════════════
    console.print("\n[bold cyan]⚡ PREFLIGHT: API Health Check[/]")
    try:
        from src.services.viral_editor.multi_provider_analyzer import (
            load_provider_keys_from_json,
            run_provider_health_check,
            MultiProviderAnalyzer,
            ALL_PROVIDERS,
        )
        load_provider_keys_from_json("api/secrets.json")
        run_provider_health_check(timeout=8)
        # Mark as done so MultiProviderAnalyzer.__init__ won't re-run it
        MultiProviderAnalyzer._health_checked = True
        import time as _t
        MultiProviderAnalyzer._last_health_check = _t.time()
        working = [p.name for p in ALL_PROVIDERS if p.api_keys]
        console.print(f"[green]✓ Preflight tamamlandı → {' → '.join(working) if working else 'Gemini only'}[/]\n")
    except Exception as e:
        console.print(f"[yellow]⚠ Preflight hatası (Gemini fallback): {e}[/]\n")

    results = []

    for idx, vpath in enumerate(pending, 1):
        vname = os.path.basename(vpath)
        tracker = Tracker()
        v_start = time.time()

        container = {"ok": False, "path": "", "title": "", "error": "", "done": False}

        def worker():
            try:
                s, p, t = process(vpath, tracker)
                container["ok"], container["path"], container["title"] = s, p, t
            except Exception as e:
                import traceback as _tb
                container["path"] = str(e)
                container["error"] = _tb.format_exc()
            container["done"] = True

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        with Live(render(vname, tracker, idx, len(pending), v_start),
                  console=console, refresh_per_second=2) as live:
            while not container["done"]:
                live.update(render(vname, tracker, idx, len(pending), v_start))
                t.join(timeout=0.5)  # non-blocking wait — avoids sleep() catching KeyboardInterrupt

        elapsed = time.time() - v_start
        results.append((vname, container["ok"], elapsed, container["title"]))

        done[vname] = {
            "status": "ok" if container["ok"] else "fail",
            "output": container["path"] if container["ok"] else None,
        }
        _save_done(done)

        icon = "✓" if container["ok"] else "✗"
        col = "green" if container["ok"] else "bold red"
        title = container["title"][:40] if container["title"] else ""
        console.print(f"[{col}]{icon}[/] {vname} {title} [{elapsed:.0f}s]")
        if not container["ok"] and container["path"]:
            # Print first 2 lines of error so user sees WHY it failed
            err_lines = container["path"].split("\n")[:3]
            for ln in err_lines:
                if ln.strip():
                    console.print(f"  [red]⛏ {ln.strip()}[/]")

    ok = sum(1 for r in results if r[1])
    console.print(f"\n[cyan]Bitti:[/] {ok}/{len(results)}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[yellow]Durduruldu[/]")
