# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Canlı Batch İlerleme Monitörü
Kullanım: python live.py
Ctrl+C ile çık.
"""
import os, sys, json, time, re, datetime

from pathlib import Path
WORKSPACE = str(Path(__file__).resolve().parent.parent.parent)
LOG_DIR   = os.path.join(WORKSPACE, "batch_logs")
DONE_LOG  = os.path.join(LOG_DIR, "completed.json")
INPUT_DIR = os.path.join(WORKSPACE, "ham videolar")
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

# ANSI
CLS  = "\033[2J\033[H"
G    = "\033[92m"; R = "\033[91m"; Y = "\033[93m"
C    = "\033[96m"; B = "\033[1m";  E = "\033[0m"
DIM  = "\033[2m";  BLU = "\033[94m"

PHASE_PATTERNS = [
    (r"PHASE 0\.5|AI DIRECTOR|MULTI-PROVIDER",    "0.5", "🤖 AI Analiz"),
    (r"PHASE 0\.6a|MONETIZATION",                 "0.6", "💰 Monetizasyon"),
    (r"PHASE 0\.6b|FINGERPRINT",                  "0.6", "🛡️  Fingerprint"),
    (r"Local QC|PHASE 0\.7a",                     "0.7", "📝 Senaryo QC"),
    (r"PHASE 0\.7b|VOICEOVER|ElevenLabs TTS",     "0.7", "🎙️  TTS Seslendirme"),
    (r"PHASE 1/5|ANALYSIS",                       "1/5", "📊 Video Analiz"),
    (r"PHASE 2/5|SCRIPTING",                      "2/5", "📝 Altyazı"),
    (r"PHASE 3/5|COMPOSING",                      "3/5", "🎬 Kompozisyon"),
    (r"PHASE 4/5|EFFECTS",                        "4/5", "🎭 Efektler"),
    (r"PHASE 5/5|SINGLE-PASS RENDER|Rendering\.\.\.", "5/5", "🚀 Render"),
    (r"PHASE 6|POST-PROCESSING",                  "6",   "🛡️  Post-Process"),
    (r"FINAL DELIVERY|VIRAL EDIT COMPLETE",       "✅",  "✅ Teslim"),
]

def _find_videos():
    if not os.path.isdir(INPUT_DIR):
        return []
    return sorted(
        f for f in os.listdir(INPUT_DIR)
        if os.path.splitext(f)[1].lower() in VIDEO_EXTS
    )

def _load_done():
    if os.path.exists(DONE_LOG):
        try:
            with open(DONE_LOG, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def _last_log_lines(video_name, n=120, batch_start: float = 0.0):
    log = os.path.join(LOG_DIR, video_name + ".log")
    if not os.path.exists(log):
        return [], 0
    mtime = os.path.getmtime(log)
    # Ignore logs that predate the current batch session
    if batch_start > 0 and mtime < batch_start - 5:
        return [], 0
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        return lines[-n:], mtime
    except Exception:
        return [], 0

def _detect_phase(lines):
    """Return the last matching phase label."""
    detected = ("─", "⏳ Başlatılıyor")
    for line in lines:
        for pattern, code, label in PHASE_PATTERNS:
            if re.search(pattern, line, re.IGNORECASE):
                detected = (code, label)
    return detected

def _detect_error(lines):
    for line in reversed(lines):
        if "❌" in line or "HATA" in line or "error" in line.lower():
            clean = line.strip()[:80]
            if clean:
                return clean
    return ""

def _progress_bar(done, total, width=30):
    filled = int(width * done / max(total, 1))
    bar = "█" * filled + "░" * (width - filled)
    pct = int(100 * done / max(total, 1))
    return f"[{bar}] {pct}%  {done}/{total}"

def _elapsed(mtime):
    if mtime == 0:
        return "─"
    secs = int(time.time() - mtime)
    if secs < 60:
        return f"{secs}s önce"
    return f"{secs // 60}dk {secs % 60}s önce"

def render(videos, done, batch_start: float = 0.0):
    total = len(videos)
    n_done = sum(1 for v in videos if v in done and done[v]["status"] == "ok")
    n_fail = sum(1 for v in videos if v in done and done[v]["status"] == "failed")
    n_pend = total - n_done - n_fail

    now = datetime.datetime.now().strftime("%H:%M:%S")
    out = []
    out.append(f"{CLS}{B}{C}╔══════════════════════════════════════════════════════╗")
    out.append(f"║  🎬  BATCH EDİTOR  —  CANLI İZLEME   {now:>13s}  ║")
    out.append(f"╚══════════════════════════════════════════════════════╝{E}")

    bar = _progress_bar(n_done, total)
    out.append(f"\n  {B}Toplam İlerleme:{E}  {G}{bar}{E}")
    out.append(f"  {G}✅ Tamamlandı: {n_done}{E}   {R}❌ Hatalı: {n_fail}{E}   {Y}⏳ Bekleyen: {n_pend}{E}\n")
    out.append(f"  {'─'*54}")

    for i, vname in enumerate(videos, 1):
        status = done.get(vname, {}).get("status", "pending")
        lines, mtime = _last_log_lines(vname, batch_start=batch_start)
        phase_code, phase_label = _detect_phase(lines)

        if status == "ok":
            out_path = done[vname].get("output", "")
            size_str = ""
            if out_path and os.path.exists(out_path):
                size_str = f" ({os.path.getsize(out_path)/1_048_576:.1f} MB)"
            out.append(f"  {G}{B}[{i}/{total}] {vname:<20s}{E}  {G}✅ TAMAM{size_str}{E}")

        elif status == "failed":
            err = done[vname].get("error", "")[:55]
            out.append(f"  {R}{B}[{i}/{total}] {vname:<20s}{E}  {R}❌ HATA: {err}{E}")

        else:
            # Pending or in-progress
            age = int(time.time() - mtime) if mtime else 0
            stuck = age > 90  # No log update > 90s = likely stuck

            if lines and age < 300:
                # Active
                color = Y if stuck else BLU
                stuck_warn = f"  {Y}⚠️  {age}s sessiz!{E}" if stuck else ""
                out.append(f"  {color}{B}[{i}/{total}] {vname:<20s}{E}  {BLU}🔄 {phase_label}{E}{stuck_warn}")

                # Last meaningful log line
                for line in reversed(lines):
                    l = line.strip()
                    if l and not l.startswith("─") and not l.startswith("═") and not l.startswith("║"):
                        if len(l) > 3:
                            trimmed = l[:72]
                            out.append(f"      {DIM}└─ {trimmed}{E}")
                            break
            else:
                out.append(f"  {DIM}[{i}/{total}] {vname:<20s}  ⏳ Bekliyor{E}")

    out.append(f"\n  {DIM}Çıkmak için Ctrl+C{E}")
    print("".join(f"{l}\n" for l in out), end="", flush=True)


def main():
    print(f"{B}Canlı monitör başlatıldı. Batch çalışmıyorsa:  python batch_edit.py{E}\n", flush=True)
    time.sleep(0.5)
    # Detect batch start from oldest log in current session
    batch_start = 0.0
    logs = [os.path.join(LOG_DIR, v + ".log") for v in _find_videos()]
    existing = [os.path.getmtime(l) for l in logs if os.path.exists(l)]
    if existing:
        batch_start = min(existing) - 2
    try:
        while True:
            videos = _find_videos()
            done   = _load_done()
            render(videos, done, batch_start)
            time.sleep(3)
    except KeyboardInterrupt:
        print(f"\n{Y}Monitör kapatıldı.{E}\n")


if __name__ == "__main__":
    main()
