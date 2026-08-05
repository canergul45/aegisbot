# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

# ViralAutoEditor v1.8
# Autonomous 16:9 → 9:16 Viral Video Editor
# Single-Pass FFmpeg Render Architecture
#
# v18 modules: color_grade, text_overlay, fingerprint_evasion,
#              capcut_signature, monetization_check, script_reviewer

from .auto_editor import ViralAutoEditor, EditPreset, PRESETS
from .color_grade import build_color_grade_filter, get_available_presets
from .text_overlay import build_hook_text_filter, build_moment_text_filters
from .fingerprint_evasion import generate_evasion_params, append_dummy_atom
from .capcut_signature import apply_capcut_signature, generate_capcut_project_stub
from .monetization_check import validate_for_monetization, generate_youtube_meta
