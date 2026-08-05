# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
import subprocess, json
p = subprocess.run(
    ['ffprobe','-v','quiet','-show_entries','format=duration,size',
     '-show_entries','stream=width,height,codec_name','-of','json',
     'ham videolar/1.mp4'],
    capture_output=True, text=True
)
d = json.loads(p.stdout)
fmt = d['format']
s = d['streams'][0]
dur = float(fmt['duration'])
size = int(fmt['size'])/1048576
print(f"Duration: {dur:.1f}s  Size: {size:.1f}MB  Resolution: {s['width']}x{s['height']}  Codec: {s['codec_name']}")
