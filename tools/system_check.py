# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
AEGIS PROTOCOL V3.2 - THE DIAGNOSTIC PROTOCOL
System Health Check & Model Pre-Loading

Verifies environment, downloads heavy models, and tests API connectivity
BEFORE the main orchestrator runs. Prevents runtime surprises.
"""

import os
import sys
import json
import time
import subprocess
import importlib.util
from pathlib import Path
from typing import Dict, List, Tuple, Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich import box
    from rich.text import Text
except ImportError:
    print("❌ Rich library not found. Install: pip install rich")
    sys.exit(1)

console = Console()


class SystemDiagnostics:
    """
    Comprehensive system health checker for AEGIS Protocol.
    Verifies dependencies, binaries, models, and API connectivity.
    """
    
    REQUIRED_PACKAGES = {
        "deepface": "DeepFace>=0.0.93",
        "playwright": "playwright>=1.48.0",
        "ffmpeg": "ffmpeg-python>=0.2.0",
        "cv2": "opencv-python>=4.10.0",
        "tf_keras": "tf-keras>=2.16.0",
        "google.genai": "google-genai>=1.0.0",
        "BingImageCreator": "BingImageCreator>=0.4.10",
        "playwright_stealth": "playwright-stealth>=1.0.2",
    }
    
    REQUIRED_DIRECTORIES = [
        "output/1_raw_images",
        "output/2_approved_images",
        "output/3_raw_videos",
        "output/4_processed_videos",
        "output/5_final_render",
        "assets/background_music",
        "assets/locations",
        "assets/luts",
        "assets/master_anchors",
        "assets/sfx_library",
        "assets/wardrobe",
        "auth/cookies",
        "db",
    ]
    
    SECRETS_PATH = "api/secrets.json"
    
    def __init__(self):
        self.results = {
            "packages": {},
            "binaries": {},
            "models": {},
            "apis": {},
            "directories": {},
        }
        self.errors = []
        self.warnings = []
    
    def check_package(self, import_name: str, package_name: str) -> bool:
        """Check if a Python package is installed."""
        try:
            importlib.import_module(import_name)
            self.results["packages"][package_name] = "✅ Installed"
            return True
        except ImportError:
            self.results["packages"][package_name] = f"❌ Missing"
            self.errors.append(f"Install {package_name}: pip install {package_name}")
            return False
    
    def check_ffmpeg(self) -> bool:
        """Check if FFmpeg binary is available in PATH."""
        try:
            result = subprocess.run(
                ["ffmpeg", "-version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                version_line = result.stdout.split('\n')[0]
                self.results["binaries"]["ffmpeg"] = f"✅ {version_line}"
                return True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        
        self.results["binaries"]["ffmpeg"] = "❌ NOT FOUND"
        self.errors.append(
            "FFmpeg is REQUIRED for video processing!\n"
            "   Download: https://ffmpeg.org/download.html\n"
            "   Add to System PATH after installation."
        )
        return False
    
    def check_playwright_browsers(self) -> bool:
        """Check if Playwright browsers are installed."""
        try:
            # Check for Chromium browser directory
            if sys.platform == "win32":
                playwright_dir = Path.home() / "AppData" / "Local" / "ms-playwright"
            else:
                playwright_dir = Path.home() / ".cache" / "ms-playwright"
            
            if playwright_dir.exists() and any(playwright_dir.iterdir()):
                chromium_dirs = list(playwright_dir.glob("chromium-*"))
                if chromium_dirs:
                    self.results["binaries"]["playwright"] = f"✅ Chromium installed ({len(chromium_dirs)} version(s))"
                    return True
            
            self.results["binaries"]["playwright"] = "⚠️  Browsers not detected"
            self.warnings.append("Run: python -m playwright install chromium")
            return False
        except Exception as e:
            self.results["binaries"]["playwright"] = f"❌ Check failed: {e}"
            return False
    
    def preload_deepface_model(self) -> bool:
        """Pre-load DeepFace VGG-Face model (~500MB)."""
        try:
            from deepface import DeepFace
            
            console.print("\n[cyan]⬇️  Pre-loading DeepFace VGG-Face Model (May take time on first run)...[/cyan]")
            
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                task = progress.add_task("Downloading/Loading Model...", total=None)
                
                start_time = time.time()
                DeepFace.build_model("VGG-Face")
                elapsed = time.time() - start_time
            
            self.results["models"]["deepface_vgg"] = f"✅ Loaded ({elapsed:.1f}s)"
            console.print(f"[green]✅ DeepFace Model Ready ({elapsed:.1f}s)[/green]")
            return True
            
        except Exception as e:
            self.results["models"]["deepface_vgg"] = f"❌ Failed: {str(e)}"
            self.errors.append(f"DeepFace model loading failed: {e}")
            return False
    
    def test_gemini_api(self) -> bool:
        """Test Gemini API connectivity."""
        try:
            from google import genai
            
            # Load API key from secrets
            if not os.path.exists(self.SECRETS_PATH):
                self.results["apis"]["gemini"] = "❌ secrets.json not found"
                self.warnings.append(f"Create {self.SECRETS_PATH} with GEMINI_API_KEY")
                return False
            
            with open(self.SECRETS_PATH, 'r', encoding='utf-8') as f:
                secrets = json.load(f)
            
            api_key = secrets.get("GEMINI_API_KEY")
            if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE" or api_key == "":
                self.results["apis"]["gemini"] = "❌ API key not configured"
                self.warnings.append("Set GEMINI_API_KEY in api/secrets.json")
                return False
            
            # Check if key looks valid (starts with AIza)
            if not api_key.startswith("AIza"):
                self.results["apis"]["gemini"] = "⚠️ API key format looks invalid"
                self.warnings.append("Gemini API keys should start with 'AIza'")
                return False
            
            # Test with working model (gemini-2.5-flash)
            client = genai.Client(api_key=api_key)
            
            start_time = time.time()
            response = client.models.generate_content(
                model="models/gemini-2.5-flash",
                contents="Hello"
            )
            latency = (time.time() - start_time) * 1000
            
            if response.text:
                self.results["apis"]["gemini"] = f"✅ Connected (Latency: {latency:.0f}ms)"
                return True
            else:
                self.results["apis"]["gemini"] = "❌ Empty response"
                return False
                
        except Exception as e:
            self.results["apis"]["gemini"] = f"❌ Error: {str(e)[:50]}"
            self.errors.append(f"Gemini API test failed: {e}")
            return False
    
    def check_bing_cookie(self) -> bool:
        """Check if Bing U cookie is configured."""
        try:
            if not os.path.exists(self.SECRETS_PATH):
                self.results["apis"]["bing"] = "❌ secrets.json not found"
                return False
            
            with open(self.SECRETS_PATH, 'r', encoding='utf-8') as f:
                secrets = json.load(f)
            
            cookie = secrets.get("BING_U_COOKIE", "")
            if len(cookie) > 10:
                masked = cookie[:8] + "..." + cookie[-4:]
                self.results["apis"]["bing"] = f"✅ Cookie configured ({masked})"
                return True
            else:
                self.results["apis"]["bing"] = "❌ Cookie missing or invalid"
                self.warnings.append(
                    "Bing cookie needed for ImageFoundry!\n"
                    "   Get _U cookie from https://bing.com/create\n"
                    "   Add to api/secrets.json as BING_U_COOKIE"
                )
                return False
                
        except Exception as e:
            self.results["apis"]["bing"] = f"❌ Error: {str(e)}"
            return False
    
    def check_dreamina_accounts(self) -> bool:
        """Check if Dreamina accounts are configured."""
        try:
            if not os.path.exists(self.SECRETS_PATH):
                self.results["apis"]["dreamina"] = "❌ secrets.json not found"
                return False
            
            with open(self.SECRETS_PATH, 'r', encoding='utf-8') as f:
                secrets = json.load(f)
            
            accounts = secrets.get("ACCOUNTS", {})
            if not accounts:
                self.results["apis"]["dreamina"] = "❌ No accounts configured"
                self.errors.append("Configure ACCOUNTS in api/secrets.json")
                return False
            
            configured_count = sum(1 for acc in accounts.values() if acc.get("username"))
            total_count = len(accounts)
            
            if configured_count > 0:
                self.results["apis"]["dreamina"] = f"✅ {configured_count}/{total_count} accounts configured"
                
                # Check for session_id
                has_session_id = any(acc.get("session_id") for acc in accounts.values())
                if has_session_id:
                    self.results["apis"]["dreamina"] += " (session_id present)"
                
                return True
            else:
                self.results["apis"]["dreamina"] = "⚠️  Accounts defined but not configured"
                self.warnings.append("Run: python tools/auth_manager.py to login")
                return False
                
        except Exception as e:
            self.results["apis"]["dreamina"] = f"❌ Error: {str(e)}"
            return False
    
    def create_directories(self) -> bool:
        """Create required output directories."""
        try:
            for dir_path in self.REQUIRED_DIRECTORIES:
                full_path = Path(dir_path)
                if not full_path.exists():
                    full_path.mkdir(parents=True, exist_ok=True)
                    self.results["directories"][dir_path] = "✅ Created"
                else:
                    self.results["directories"][dir_path] = "✅ Exists"
            return True
        except Exception as e:
            self.errors.append(f"Directory creation failed: {e}")
            return False
    
    def display_results(self):
        """Display comprehensive results dashboard."""
        console.print()
        console.print(Panel.fit(
            "[bold cyan]🔬 AEGIS PROTOCOL - SYSTEM DIAGNOSTICS[/bold cyan]\n"
            "[dim]Phase 8: Environment Health Check & Model Pre-Loading[/dim]",
            border_style="cyan",
            box=box.DOUBLE
        ))
        
        # Package Status
        console.print("\n[bold yellow]📦 PYTHON PACKAGES[/bold yellow]")
        pkg_table = Table(show_header=False, box=box.SIMPLE)
        for pkg, status in self.results["packages"].items():
            pkg_table.add_row(f"  {pkg}", status)
        console.print(pkg_table)
        
        # Binaries Status
        console.print("\n[bold yellow]🔧 SYSTEM BINARIES[/bold yellow]")
        bin_table = Table(show_header=False, box=box.SIMPLE)
        for binary, status in self.results["binaries"].items():
            bin_table.add_row(f"  {binary}", status)
        console.print(bin_table)
        
        # Models Status
        if self.results["models"]:
            console.print("\n[bold yellow]🧠 AI MODELS[/bold yellow]")
            model_table = Table(show_header=False, box=box.SIMPLE)
            for model, status in self.results["models"].items():
                model_table.add_row(f"  {model}", status)
            console.print(model_table)
        
        # API Status
        console.print("\n[bold yellow]🌐 API CONNECTIVITY[/bold yellow]")
        api_table = Table(show_header=False, box=box.SIMPLE)
        for api, status in self.results["apis"].items():
            api_table.add_row(f"  {api}", status)
        console.print(api_table)
        
        # Errors
        if self.errors:
            console.print("\n[bold red]❌ ERRORS FOUND:[/bold red]")
            for i, error in enumerate(self.errors, 1):
                console.print(f"[red]{i}. {error}[/red]")
        
        # Warnings
        if self.warnings:
            console.print("\n[bold yellow]⚠️  WARNINGS:[/bold yellow]")
            for i, warning in enumerate(self.warnings, 1):
                console.print(f"[yellow]{i}. {warning}[/yellow]")
        
        # Summary
        console.print()
        if not self.errors:
            console.print(Panel(
                "[bold green]✅ ALL SYSTEMS OPERATIONAL[/bold green]\n"
                "[dim]Ready to run orchestrator.py[/dim]",
                border_style="green",
                box=box.DOUBLE
            ))
            return True
        else:
            console.print(Panel(
                f"[bold red]❌ {len(self.errors)} CRITICAL ISSUE(S) FOUND[/bold red]\n"
                "[dim]Fix errors above before running orchestrator[/dim]",
                border_style="red",
                box=box.DOUBLE
            ))
            return False
    
    def run_full_diagnostics(self) -> bool:
        """Execute all health checks sequentially."""
        console.print("[cyan]Starting system diagnostics...[/cyan]\n")
        
        # 1. Package Check
        console.print("[bold]Checking Python packages...[/bold]")
        for import_name, package_name in self.REQUIRED_PACKAGES.items():
            self.check_package(import_name, package_name.split(">=")[0])
        
        # 2. Binary Check
        console.print("\n[bold]Checking system binaries...[/bold]")
        self.check_ffmpeg()
        self.check_playwright_browsers()
        
        # 3. Model Pre-loading
        console.print("\n[bold]Pre-loading AI models...[/bold]")
        if self.results["packages"].get("DeepFace", "").startswith("✅"):
            self.preload_deepface_model()
        else:
            console.print("[yellow]Skipping DeepFace - package not installed[/yellow]")
        
        # 4. API Tests
        console.print("\n[bold]Testing API connectivity...[/bold]")
        self.test_gemini_api()
        self.check_bing_cookie()
        self.check_dreamina_accounts()
        
        # 5. Directory Creation
        console.print("\n[bold]Creating required directories...[/bold]")
        self.create_directories()
        
        # Display Results
        success = self.display_results()
        
        return success


def main():
    """Main entry point."""
    diagnostics = SystemDiagnostics()
    
    try:
        success = diagnostics.run_full_diagnostics()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        console.print("\n[yellow]⚠️  Diagnostics interrupted by user[/yellow]")
        sys.exit(1)
    except Exception as e:
        console.print(f"\n[red]❌ Unexpected error: {e}[/red]")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
