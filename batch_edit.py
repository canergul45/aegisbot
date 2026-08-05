# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
Autonomous Batch Editor  v18

'ham videolar' klasöründeki TÜM videoları sırayla edit eder.
Her video tamamen otonom işlenir.

Özellikler:
- Hata YOKLUĞA SAYILMAZ: her hata loglanır, bir sonraki videoya geçilir
- Hiçbir zaman sessizce takılmaz (sleep yok, pass yok)
- Her videonun kendi log dosyası var
- Tamamlanan videoları tekrar işlemez (--force ile zorlanabilir)
- Cikti: erg studio klasoru (masaustu)

Kullanım:
    python batch_edit.py              # yeni videoları işle
    python batch_edit.py --force      # hepsini yeniden işle
    python batch_edit.py --check      # sadece provider sağlık testi yap
"""

import sys
import os
import json
import time
import traceback
import datetime
import argparse

sys.path.insert(0, os.path.dirname(__file__))

#  Paths 
WORKSPACE     = os.path.dirname(os.path.abspath(__file__))
INPUT_DIR     = os.path.join(WORKSPACE, "ham videolar")
OUTPUT_DIR    = r"C:\Users\CAN ERGÜL\OneDrive\Masaüstü\erg studio"
LOG_DIR       = os.path.join(WORKSPACE, "batch_logs")
DONE_LOG      = os.path.join(LOG_DIR, "completed.json")
MUSIC_PATH    = os.path.join(WORKSPACE, "music", "cathedral_of_asphalt.mp3")
WATERMARK     = os.path.join(WORKSPACE, "watermark", "watermark.png")

VIDEO_EXTS    = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

#  Colors 
G = "\033[92m"; R = "\033[91m"; Y = "\033[93m"; C = "\033[96m"; B = "\033[1m"; E = "\033[0m"


# 
#  Helpers
# 

def _ensure_dirs():
    os.makedirs(INPUT_DIR,  exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(LOG_DIR,    exist_ok=True)


def _load_done() -> dict:
    if os.path.exists(DONE_LOG):
        try:
            with open(DONE_LOG, encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"{Y}  completed.json okunamadı ({exc}), sıfırdan başlıyorum.{E}")
            return {}
    return {}


def _save_done(done: dict):
    with open(DONE_LOG, "w", encoding="utf-8") as f:
        json.dump(done, f, indent=2, ensure_ascii=False)


def _find_videos() -> list:
    if not os.path.isdir(INPUT_DIR):
        return []
    videos = []
    for entry in sorted(os.listdir(INPUT_DIR)):
        if os.path.splitext(entry)[1].lower() in VIDEO_EXTS:
            videos.append(os.path.join(INPUT_DIR, entry))
    return videos


def _log_path(video_name: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in video_name)
    return os.path.join(LOG_DIR, f"{safe}.log")


class _TeeLogger:
    """Writes to both stdout and a log file simultaneously."""
    def __init__(self, logfile_path: str):
        self._stdout = sys.stdout
        self._file = open(logfile_path, "w", encoding="utf-8")

    def write(self, data):
        self._stdout.write(data)
        self._stdout.flush()
        self._file.write(data)
        self._file.flush()

    def flush(self):
        self._stdout.flush()
        self._file.flush()

    def close(self):
        self._file.close()

    def fileno(self):
        return self._stdout.fileno()

    def restore(self):
        sys.stdout = self._stdout
        self._file.close()


# 
#  Edit Config (shared for all videos)
# 

def _make_config():
    from viral_editor.auto_editor import EditPreset
    return EditPreset(
        crop_mode='center',
        enable_zoom=True,
        zoom_max=1.12,
        color_contrast=1.12,
        color_saturation=1.18,
        add_subtitles=True,
        use_karaoke=True,
        whisper_model='tiny',
        language='tr',
        enable_hook=False,
        add_emojis=True,
        emoji_size=64,
        max_emoji_overlays=6,
        add_sfx=True,
        sfx_volume=0.4,
        use_gemini=True,
        use_narration=True,
        tts_provider='elevenlabs',
        elevenlabs_voice='eric',
        narration_volume=1.0,
        original_audio_volume=0.12,
        music_path=MUSIC_PATH,
        music_volume=0.10,
        watermark_path=WATERMARK,
        output_width=1080,
        output_height=1920,
        crf=16,
        preset='slow',
        enable_stealth=True,
        enable_fingerprint_evasion=True,
        enable_capcut_signature=True,
        color_grade_preset='cool_restoration_blue',
        enable_vignette=False,
        enable_film_grain=False,
        enable_text_overlays=False,
        enable_hook_text=False,
        enable_monetization_check=True,
        eq_preset='voice_clarity',
        narration_db=-6.0,
        original_audio_db=-18.0,
        music_db=-14.0,
        sfx_db=-14.0,
    )


# 
#  Single Video Processor
# 

def process_video(video_path: str, idx: int, total: int):
    """
    Edit a single video. Returns (success: bool, output_or_error: str).
    NEVER raises  all exceptions are caught, logged, and returned as failure.
    """
    video_name = os.path.basename(video_path)
    log_file   = _log_path(video_name)
    # Use relative path to avoid drive-letter colon issue in FFmpeg ASS filter
    _stem = os.path.splitext(video_name)[0]
    out_tmp    = os.path.join("output", "final", f"{_stem}_edited.mp4")

    tee = _TeeLogger(log_file)
    sys.stdout = tee

    start_time = time.time()
    success = False
    result_path = ""

    try:
        print(f"\n{'='*60}")
        print(f"  [{idx}/{total}] {video_name}")
        print(f"  Log: {log_file}")
        print(f"{'='*60}\n")

        os.makedirs(os.path.dirname(out_tmp), exist_ok=True)

        from viral_editor.auto_editor import ViralAutoEditor
        config = _make_config()
        editor = ViralAutoEditor()

        result = editor.process(
            input_path=video_path,
            output_path=out_tmp,
            config=config,
        )

        elapsed = round(time.time() - start_time, 1)

        if result and os.path.exists(result):
            size_mb = os.path.getsize(result) / 1_048_576
            print(f"\n   BAŞARILI  {os.path.basename(result)} ({size_mb:.1f} MB, {elapsed}s)")
            success = True
            result_path = result
        else:
            raise FileNotFoundError(
                f"process() döndürdü ama dosya yok: '{result}'"
            )

    except KeyboardInterrupt:
        tee.restore()
        raise

    except Exception:
        elapsed = round(time.time() - start_time, 1)
        tb = traceback.format_exc()
        print(f"\n   HATA ({elapsed}s):\n{tb}")
        result_path = tb.strip().splitlines()[-1]

    finally:
        tee.restore()

    return success, result_path


# 
#  Main
# 

def main():
    parser = argparse.ArgumentParser(description="Autonomous Batch Editor v18")
    parser.add_argument("--force", action="store_true",
                        help="Daha önce işlenenleri de yeniden edit et")
    parser.add_argument("--check", action="store_true",
                        help="Sadece provider sağlık testi çalıştır")
    args = parser.parse_args()

    _ensure_dirs()

    if args.check:
        import check_providers
        check_providers.main()
        return

    # ── API Health Check DEVRE DIŞI — hız için kaldırıldı ──
    # studio.py dashboard kullan, veya --check ile çalıştır

    #  Find videos 
    all_videos = _find_videos()
    if not all_videos:
        print(f"\n{Y}  'ham videolar' klasöründe video bulunamadı.")
        print(f"   Beklenen konum: {INPUT_DIR}{E}\n")
        sys.exit(0)

    done  = _load_done() if not args.force else {}
    if args.force:
        # Clear old log files to avoid monitor confusion
        import glob as _glob
        for _old in _glob.glob(os.path.join(LOG_DIR, "*.log")):
            try:
                os.remove(_old)
            except Exception:
                pass
    pending = [v for v in all_videos if os.path.basename(v) not in done]
    already = len(all_videos) - len(pending)

    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"\n{B}{C}")
    print(f"         BATCH EDITOR v18  OTONOM MOD                   ")
    print(f"{E}")
    print(f"  Tarih        : {ts}")
    print(f"  Toplam video : {len(all_videos)}")
    print(f"  Bekliyor     : {len(pending)}")
    print(f"  Zaten yapıldı: {already}")
    print(f"  Giriş        : {INPUT_DIR}")
    print(f"  Çıkış        : {OUTPUT_DIR}")
    print(f"  Loglar       : {LOG_DIR}")

    if not pending:
        print(f"\n{G} Tüm videolar zaten işlendi. --force ile zorla.{E}\n")
        return

    print(f"\n  Sıra:")
    for i, v in enumerate(pending, 1):
        print(f"    {i}. {os.path.basename(v)}")
    print()

    #  Process each video 
    succeeded = []
    failed    = []

    for idx, video_path in enumerate(pending, 1):
        video_name = os.path.basename(video_path)

        success, result = process_video(video_path, idx, len(pending))

        entry = {
            "status":    "ok" if success else "failed",
            "timestamp": datetime.datetime.now().isoformat(),
            "log":       _log_path(video_name),
        }
        if success:
            entry["output"] = result
            succeeded.append(video_name)
        else:
            entry["error"] = result
            failed.append(video_name)

        done[video_name] = entry
        _save_done(done)

        # Print mini status between videos
        status_color = G if success else R
        icon = "" if success else ""
        print(f"\n{status_color}{icon} [{idx}/{len(pending)}] {video_name}{E}\n")

    #  Final summary 
    print(f"\n{B}{C}{''*60}")
    print(f"  BATCH TAMAMLANDI")
    print(f"{''*60}{E}")

    if succeeded:
        print(f"\n{G}   Başarılı ({len(succeeded)}):{E}")
        for name in succeeded:
            out = done[name].get("output", "")
            print(f"      {name}")
            if out:
                print(f"        {out}")

    if failed:
        print(f"\n{R}   Başarısız ({len(failed)}):{E}")
        for name in failed:
            print(f"      {name}")
            print(f"       Log : {done[name].get('log', '')}")
            err = done[name].get("error", "")
            if err:
                print(f"       Son hata: {err[:120]}")

    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{Y}  Durduruldu.{E}\n")
        sys.exit(1)
