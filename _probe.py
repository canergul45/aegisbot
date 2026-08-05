# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
import subprocess, json
r = subprocess.run(
    ['ffprobe', '-v', 'quiet', '-show_streams', '-of', 'json',
     r'C:\Users\CAN ERGÜL\OneDrive\Masaüstü\erg studio\1.mp4'],
    capture_output=True, text=True
)
d = json.loads(r.stdout)
for s in d['streams']:
    ct = s['codec_type']
    cn = s['codec_name']
    extra = ""
    if ct == 'audio':
        extra = f" channels={s.get('channels','')} sample_rate={s.get('sample_rate','')}"
    elif ct == 'video':
        extra = f" {s.get('width','')}x{s.get('height','')} {s.get('r_frame_rate','')}"
    print(f"  {ct}: {cn}{extra}")
