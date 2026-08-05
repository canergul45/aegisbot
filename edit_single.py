# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""Edit only 1.mp4 as a test run."""
import sys, os, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Clear 1.mp4 from completed.json if present
DONE_LOG = os.path.join("batch_logs", "completed.json")
if os.path.exists(DONE_LOG):
    with open(DONE_LOG, encoding="utf-8") as f:
        done = json.load(f)
    if "1.mp4" in done:
        del done["1.mp4"]
        with open(DONE_LOG, "w", encoding="utf-8") as f:
            json.dump(done, f, indent=2, ensure_ascii=False)
        print("  1.mp4 completed.json'dan silindi, yeniden islenecek.")

from batch_edit import process_video, _ensure_dirs, _save_done, _load_done, OUTPUT_DIR

_ensure_dirs()

video_path = os.path.join("ham videolar", "1.mp4")
if not os.path.exists(video_path):
    print(f"HATA: {video_path} bulunamadi!")
    sys.exit(1)

print(f"\n{'='*60}")
print(f"  TEK VIDEO TEST: 1.mp4")
print(f"  Cikis: {OUTPUT_DIR}")
print(f"{'='*60}\n")

success, result = process_video(video_path, 1, 1)

if success:
    print(f"\n  BASARILI! Cikti: {result}")
    size_mb = os.path.getsize(result) / 1_048_576
    print(f"  Boyut: {size_mb:.1f} MB")
    
    # Save to completed.json
    done = _load_done()
    done["1.mp4"] = {
        "status": "ok",
        "output": result,
    }
    _save_done(done)
else:
    print(f"\n  HATA! {result}")
    sys.exit(1)
