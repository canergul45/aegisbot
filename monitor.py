# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
AEGIS MONITOR — Live Batch Progress Dashboard
Canlı ilerleme çubuğu + tüm aşamalar + log tail
"""
import sys, os, json, re, time, glob, threading
from collections import OrderedDict

from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.panel import Panel
from rich.layout import Layout
from rich.text import Text
from rich.progress import Progress, BarColumn, TextColumn, SpinnerColumn, TimeElapsedColumn
from rich import box

WORKSPACE  = os.path.dirname(os.path.abspath(__file__))
INPUT_DIR  = os.path.join(WORKSPACE, "ham videolar")
OUTPUT_DIR = r"C:\Users\CAN ERGÜL\OneDrive\Masaüstü\erg studio"
LOG_DIR    = os.path.join(WORKSPACE, "batch_logs")
DONE_LOG   = os.path.join(LOG_DIR, "completed.json")
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

console = Console()

# ── Phase definitions ──────────────────────────────────────────
PHASES = [
    ("INIT",     "Başlat",    "⚡"),
    ("AI",       "AI Analiz", "🤖"),
    ("SEO",      "YouTube",   "📺"),
    ("MONET",    "Monetize",  "💰"),
    ("STEALTH",  "Stealth",   "🛡️"),
    ("NARR_QC",  "Script QC", "✍️"),
    ("NARR_TTS", "TTS",       "🎙️"),
    ("ANALYZE",  "Analiz",    "📊"),
    ("SCRIPT",   "Altyazı",   "📝"),
    ("COMPOSE",  "Kurgu",     "🎬"),
    ("EFFECTS",  "Efekt",     "✨"),
    ("RENDER",   "Render",    "🎥"),
    ("POST",     "Post",      "🛡️"),
    ("DELIVER",  "Teslimat",  "🚀"),
]

PHASE_IDS   = [p[0] for p in PHASES]
PHASE_NAMES = {p[0]: p[1] for p in PHASES}
PHASE_ICONS = {p[0]: p[2] for p in PHASES}
TOTAL_PHASES = len(PHASES)

PHASE_PATTERNS = [
    (r"AI DIRECTOR",      "AI"),
    (r"YOUTUBE SEO",      "SEO"),
    (r"MONETIZATION",     "MONET"),
    (r"FINGERPRINT",      "STEALTH"),
    (r"NARRATION.*QC",    "NARR_QC"),
    (r"NARRATION.*TTS",   "NARR_TTS"),
    (r"PHASE 1",          "ANALYZE"),
    (r"PHASE 2",          "SCRIPT"),
    (r"PHASE 3",          "COMPOSE"),
    (r"PHASE 4",          "EFFECTS"),
    (r"PHASE 5",          "RENDER"),
    (r"PHASE 6",          "POST"),
    (r"FINAL DELIVERY",   "DELIVER"),
    (r"VIRAL EDIT COMPLETE", "DONE"),
]

FAIL_PATTERNS = [
    r"Traceback",
    r"❌.*tükendi",
    r"FATAL",
    r"✗",
]

# ── Video State ────────────────────────────────────────────────
class VideoState:
    def __init__(self, name: str):
        self.name = name
        self.current_phase = "INIT"
        self.done_phases: list[str] = []
        self.phase_times: dict[str, float] = {}
        self.last_log_line = ""
        self.log_lines: list[str] = []  # last N lines for tail
        self.status = "waiting"  # waiting, active, ok, fail
        self.start_time: float | None = None
        self.end_time: float | None = None
        self.title = ""
        self._file_pos = 0
        self._log_path = ""

    @property
    def phase_index(self) -> int:
        if self.status == "ok":
            return TOTAL_PHASES
        if self.current_phase in PHASE_IDS:
            return PHASE_IDS.index(self.current_phase)
        return 0

    @property
    def elapsed(self) -> float:
        if not self.start_time:
            return 0.0
        end = self.end_time or time.time()
        return end - self.start_time

    def feed_line(self, line: str):
        s = line.rstrip()
        if not s:
            return

        # Keep last 5 meaningful lines for tail display
        clean = s.strip()
        if clean and len(clean) > 2:
            self.log_lines.append(clean)
            if len(self.log_lines) > 5:
                self.log_lines = self.log_lines[-5:]
            self.last_log_line = clean

        # Detect phase transitions
        for pat, ph in PHASE_PATTERNS:
            if re.search(pat, s, re.I):
                if ph == "DONE":
                    self.status = "ok"
                    self.end_time = time.time()
                    if self.current_phase not in self.done_phases:
                        self.done_phases.append(self.current_phase)
                    self.current_phase = "DELIVER"
                    if "DELIVER" not in self.done_phases:
                        self.done_phases.append("DELIVER")
                    return
                if self.current_phase not in self.done_phases:
                    self.done_phases.append(self.current_phase)
                self.current_phase = ph
                self.phase_times[ph] = time.time()
                break

        # Detect failure
        for fp in FAIL_PATTERNS:
            if re.search(fp, s):
                # Only mark fail if it's the final ✗ (not intermediate retries)
                if s.strip().startswith("✗"):
                    self.status = "fail"
                    self.end_time = time.time()

        # Extract title from output path
        m = re.search(r"erg studio\\(.+?)\.mp4", s)
        if m:
            self.title = m.group(1)


# ── Monitor Engine ─────────────────────────────────────────────
class Monitor:
    def __init__(self):
        self.videos: OrderedDict[str, VideoState] = OrderedDict()
        self._discover_videos()

    def _discover_videos(self):
        """Find all videos from input folder"""
        if not os.path.isdir(INPUT_DIR):
            return
        for f in sorted(os.listdir(INPUT_DIR)):
            ext = os.path.splitext(f)[1].lower()
            if ext in VIDEO_EXTS:
                vs = VideoState(f)
                vs._log_path = self._log_path(f)
                self.videos[f] = vs

    def _log_path(self, vname: str) -> str:
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in vname)
        return os.path.join(LOG_DIR, f"{safe}.log")

    def tick(self):
        """Read new log data + completed.json"""
        # Read completed.json
        done_data = {}
        if os.path.exists(DONE_LOG):
            try:
                with open(DONE_LOG, encoding="utf-8") as f:
                    done_data = json.load(f)
            except:
                pass

        for vname, vs in self.videos.items():
            # Update from completed.json
            if vname in done_data:
                d = done_data[vname]
                if d.get("status") == "ok" and vs.status != "ok":
                    vs.status = "ok"
                    vs.end_time = time.time()
                    vs.done_phases = list(PHASE_IDS)
                    vs.current_phase = "DELIVER"
                    if d.get("output"):
                        m = re.search(r"[/\\]([^/\\]+)\.mp4$", d["output"])
                        if m:
                            vs.title = m.group(1)
                elif d.get("status") == "fail" and vs.status not in ("ok", "active"):
                    vs.status = "fail"
                    vs.end_time = time.time()

            # Read new log lines
            lp = vs._log_path
            if not os.path.exists(lp):
                continue

            try:
                fsize = os.path.getsize(lp)
                if fsize <= vs._file_pos:
                    continue  # no new data

                with open(lp, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(vs._file_pos)
                    new_data = f.read()
                    vs._file_pos = f.tell()

                if new_data:
                    if vs.status == "waiting":
                        vs.status = "active"
                        vs.start_time = vs.start_time or time.time()

                    for line in new_data.split("\n"):
                        vs.feed_line(line)

            except (IOError, PermissionError):
                pass

        # Detect which video is currently active (being written to)
        active_found = False
        for vname, vs in self.videos.items():
            if vs.status == "active":
                active_found = True


def _phase_progress_bar(vs: VideoState) -> Text:
    """Build a visual progress bar for phases"""
    total = TOTAL_PHASES
    done = vs.phase_index
    if vs.status == "ok":
        done = total

    bar_width = 28
    filled = int(bar_width * done / total) if total > 0 else 0
    empty = bar_width - filled

    bar = Text()
    bar.append("█" * filled, style="green" if vs.status == "ok" else "cyan")
    if vs.status == "active" and filled < bar_width:
        # Animated pulse on active
        pulse_chars = ["░", "▒", "▓", "█"]
        pulse_idx = int(time.time() * 4) % len(pulse_chars)
        bar.append(pulse_chars[pulse_idx], style="yellow bold")
        bar.append("░" * (empty - 1), style="dim")
    else:
        bar.append("░" * empty, style="dim")

    pct = int(100 * done / total) if total > 0 else 0
    bar.append(f" {pct}%", style="bold white" if vs.status == "active" else "dim")
    return bar


def _status_icon(vs: VideoState) -> Text:
    if vs.status == "ok":
        return Text("✅ OK", style="bold green")
    elif vs.status == "fail":
        return Text("❌ FAIL", style="bold red")
    elif vs.status == "active":
        spinners = ["◐", "◓", "◑", "◒"]
        idx = int(time.time() * 3) % len(spinners)
        return Text(f"{spinners[idx]} AKTİF", style="bold yellow")
    else:
        return Text("⏳ Bekliyor", style="dim")


def _elapsed_text(vs: VideoState) -> Text:
    e = vs.elapsed
    if e <= 0:
        return Text("—", style="dim")
    m, s = divmod(int(e), 60)
    if m > 0:
        return Text(f"{m}m{s:02d}s", style="bright_white" if vs.status == "active" else "dim")
    return Text(f"{s}s", style="bright_white" if vs.status == "active" else "dim")


def build_dashboard(monitor: Monitor) -> Table:
    """Build the main dashboard table"""
    # Header
    header = Table(box=None, show_header=False, expand=True, padding=0)
    header.add_column(ratio=1)
    spinners = ["◢", "◣", "◤", "◥"]
    sp = spinners[int(time.time() * 2) % len(spinners)]

    total_vids = len(monitor.videos)
    ok_count = sum(1 for v in monitor.videos.values() if v.status == "ok")
    fail_count = sum(1 for v in monitor.videos.values() if v.status == "fail")
    active_count = sum(1 for v in monitor.videos.values() if v.status == "active")

    # Main overview table
    main = Table(
        box=box.HEAVY_HEAD,
        expand=True,
        show_lines=True,
        title=f"{sp} AEGIS STUDIO — Live Monitor {sp}",
        title_style="bold cyan",
        caption=f"✅ {ok_count}  ❌ {fail_count}  🔄 {active_count}  ⏳ {total_vids - ok_count - fail_count - active_count}  |  Toplam: {total_vids}",
        caption_style="dim",
    )
    main.add_column("Video", style="cyan", width=12, no_wrap=True)
    main.add_column("Durum", width=12, justify="center")
    main.add_column("Aşama", width=18, no_wrap=True)
    main.add_column("İlerleme", width=36)
    main.add_column("Süre", width=8, justify="right")
    main.add_column("Son Log", ratio=1, no_wrap=True, overflow="ellipsis")

    for vname, vs in monitor.videos.items():
        # Current phase name
        if vs.status == "ok":
            phase_text = Text("✅ Tamamlandı", style="green")
        elif vs.status == "fail":
            phase_text = Text("❌ " + PHASE_NAMES.get(vs.current_phase, "?"), style="red")
        elif vs.status == "active":
            icon = PHASE_ICONS.get(vs.current_phase, "")
            phase_text = Text(f"{icon} {PHASE_NAMES.get(vs.current_phase, '?')}", style="bold yellow")
        else:
            phase_text = Text("—", style="dim")

        # Last log line (truncated)
        last = vs.last_log_line[:60] if vs.last_log_line else "—"
        log_style = "dim" if vs.status in ("ok", "waiting") else "white"
        if vs.status == "fail":
            log_style = "red"

        main.add_row(
            Text(vname, style="bold white" if vs.status == "active" else "cyan"),
            _status_icon(vs),
            phase_text,
            _phase_progress_bar(vs),
            _elapsed_text(vs),
            Text(last, style=log_style),
        )

    return main


def build_detail_panel(monitor: Monitor) -> Panel:
    """Build detail panel for the active video"""
    active = None
    for vs in monitor.videos.values():
        if vs.status == "active":
            active = vs
            break

    if not active:
        # Show last completed
        for vs in reversed(list(monitor.videos.values())):
            if vs.status == "ok":
                active = vs
                break

    if not active:
        return Panel("Aktif video yok", title="📋 Detay", border_style="dim")

    # Build phase detail table
    detail = Table(box=box.SIMPLE, show_header=False, expand=True, padding=(0, 1))
    detail.add_column("", width=3)
    detail.add_column("", width=14)
    detail.add_column("", width=8, justify="right")

    for ph_id, ph_name, ph_icon in PHASES:
        if ph_id in active.done_phases:
            ico = Text("✓", style="green")
            nm = Text(f"{ph_icon} {ph_name}", style="dim green")
            t = active.phase_times.get(ph_id)
            # calc elapsed for this phase
            idx_in_done = active.done_phases.index(ph_id)
            if idx_in_done + 1 < len(active.done_phases):
                next_ph = active.done_phases[idx_in_done + 1]
                ph_el = active.phase_times.get(next_ph, 0) - active.phase_times.get(ph_id, 0)
            else:
                ph_el = time.time() - active.phase_times.get(ph_id, time.time())
            tm = Text(f"{ph_el:.1f}s", style="dim")
        elif ph_id == active.current_phase:
            ico = Text("●", style="bold yellow")
            nm = Text(f"{ph_icon} {ph_name}", style="bold white")
            ph_el = time.time() - active.phase_times.get(ph_id, time.time())
            tm = Text(f"{ph_el:.1f}s", style="yellow bold")
        else:
            ico = Text("○", style="dim")
            nm = Text(f"  {ph_name}", style="dim")
            tm = Text("—", style="dim")
        detail.add_row(ico, nm, tm)

    # Append tail lines
    tail_text = Text()
    for line in active.log_lines[-5:]:
        truncated = line[:80]
        if "✓" in truncated or "✅" in truncated:
            tail_text.append(truncated + "\n", style="green")
        elif "❌" in truncated or "✗" in truncated or "error" in truncated.lower():
            tail_text.append(truncated + "\n", style="red")
        elif "⚠" in truncated:
            tail_text.append(truncated + "\n", style="yellow")
        else:
            tail_text.append(truncated + "\n", style="white")

    content = Table(box=None, show_header=False, expand=True, padding=0)
    content.add_column(ratio=1)
    content.add_column(ratio=2)
    content.add_row(detail, tail_text)

    title_str = active.title if active.title else active.name
    border = "green" if active.status == "ok" else "yellow" if active.status == "active" else "red"
    return Panel(content, title=f"📋 {title_str}", border_style=border, expand=True)


def build_full(monitor: Monitor):
    """Build complete layout"""
    layout = Table(box=None, show_header=False, expand=True, padding=0)
    layout.add_column(ratio=1)
    layout.add_row(build_dashboard(monitor))
    layout.add_row(Text(""))
    layout.add_row(build_detail_panel(monitor))
    return layout


def main():
    monitor = Monitor()

    if not monitor.videos:
        console.print("[red]'ham videolar/' klasöründe video bulunamadı![/]")
        return

    console.clear()
    console.print("[bold cyan]AEGIS MONITOR başlatıldı — Ctrl+C ile çık[/]\n")

    # Initial read — catch up with existing logs
    for vname, vs in monitor.videos.items():
        lp = vs._log_path
        if os.path.exists(lp):
            try:
                with open(lp, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                    vs._file_pos = len(content.encode("utf-8"))
                    # Actually seek to end in bytes
                vs._file_pos = os.path.getsize(lp)
                # Parse all existing content
                if content:
                    vs.status = "active"
                    for line in content.split("\n"):
                        vs.feed_line(line)
                    if vs.status == "active":
                        # Check if it was actually completed
                        pass
                    # Estimate start time from file mod time
                    vs.start_time = os.path.getmtime(lp) - vs.elapsed if vs.elapsed > 0 else os.path.getctime(lp)
            except:
                pass

    # Initial tick to load completed.json
    monitor.tick()

    try:
        with Live(build_full(monitor), console=console, refresh_per_second=4, screen=True) as live:
            while True:
                monitor.tick()
                live.update(build_full(monitor))
                time.sleep(0.25)
    except KeyboardInterrupt:
        console.print("\n[yellow]Monitor durduruldu.[/]")


if __name__ == "__main__":
    main()
