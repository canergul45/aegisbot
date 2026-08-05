# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
AEGIS PROTOCOL - V3 to V4 Migration Script
Archives legacy code and prepares V4 structure
"""
import os
import shutil
from pathlib import Path
from datetime import datetime

def migrate_v3_to_v4():
    """Archive V3 code and prepare V4 structure"""
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_dir = f'archive_v3_{timestamp}'
    
    print(f"📦 Creating archive: {archive_dir}/")
    os.makedirs(archive_dir, exist_ok=True)
    
    # Files to archive (remove from production)
    archive_files = [
        'core/engine_dreamina.py',
        'core/navigator.py',
        'core/image_foundry.py',
        'core/auditor.py',
        'core/orchestrator.py',
        'auth/cookies/',
        'run_genesis.py',
        'setup_studio.py',
        # Documentation files to archive
        'PHASE_6_COMPLETE.md',
        'PHASE_7_COMPLETE.md',
        'CHAMELEON_PROTOCOL.md',
        'GENESIS_QUICKSTART.md',
        'IMPLEMENTATION.md',
        'INSTALLATION_PHASE6.md',
        'KEYMASTER_GUIDE.md',
        'QUICKSTART.md',
        'SYSTEM_HANDOVER.txt',
        'API_KEYS_CONFIGURED.md',
        'ARCHITECTURE.md',
        'DURUM_RAPORU.txt',
    ]
    
    archived_count = 0
    for item in archive_files:
        if os.path.exists(item):
            dest = os.path.join(archive_dir, item)
            os.makedirs(os.path.dirname(dest) if os.path.dirname(dest) else archive_dir, exist_ok=True)
            try:
                if os.path.isdir(item):
                    shutil.copytree(item, dest)
                    shutil.rmtree(item)
                else:
                    shutil.copy2(item, dest)
                    os.remove(item)
                print(f"  ✓ Archived: {item}")
                archived_count += 1
            except Exception as e:
                print(f"  ⚠ Could not archive {item}: {e}")
    
    # Files to keep (proven components)
    keep_files = [
        'core/ai_critic.py',       # Biometric quality checker
        'core/post_prod.py',       # FFmpeg video processing
        'core/database.py',        # SQLite persistence
        'core/memory.py',          # Visual memory system
        'core/config_loader.py',   # Configuration management
        'core/__init__.py',        # Package init
    ]
    
    print("\n📌 Keeping essential components:")
    for file in keep_files:
        if os.path.exists(file):
            print(f"  ✓ {file}")
        else:
            print(f"  ⚠ {file} (not found)")
    
    # Create V4 directory structure
    v4_dirs = [
        'core',
        'extensions',
        'workflows',
        'config',
        'output/images',
        'output/videos',
        'output/final',
        'auth'
    ]
    
    print("\n📁 Creating V4 structure:")
    for dir_path in v4_dirs:
        os.makedirs(dir_path, exist_ok=True)
        print(f"  ✓ {dir_path}/")
    
    print(f"\n✅ Migration complete!")
    print(f"   Archived {archived_count} files to: {archive_dir}/")
    print("   Ready for V4 implementation")
    
    return archive_dir

if __name__ == '__main__':
    migrate_v3_to_v4()
