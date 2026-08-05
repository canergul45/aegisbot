# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
AEGIS PROTOCOL V3.2 - AUTO-INSTALLER
Complete system setup with dependency installation and model pre-loading.
"""

import os
import sys
import json
import subprocess
from pathlib import Path

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich import box
except ImportError:
    print("Installing Rich library first...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "rich"])
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich import box

console = Console()


class DependencyInstaller:
    """Automated dependency installer and system setup."""
    
    def __init__(self):
        self.root_dir = Path(__file__).parent.parent
        self.requirements_file = self.root_dir / "requirements.txt"
        self.secrets_file = self.root_dir / "api" / "secrets.json"
        self.errors = []
        self.warnings = []
    
    def run_command(self, cmd: list, description: str) -> bool:
        """
        Run a shell command and return success status.
        
        Args:
            cmd: Command as list
            description: Human-readable description
            
        Returns:
            True if successful, False otherwise
        """
        try:
            console.print(f"[cyan]→ {description}...[/cyan]")
            result = subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                text=True
            )
            console.print(f"[green]✓ {description} - Success[/green]")
            return True
        except subprocess.CalledProcessError as e:
            console.print(f"[red]✗ {description} - Failed[/red]")
            console.print(f"[red]{e.stderr}[/red]")
            self.errors.append(f"{description}: {e.stderr}")
            return False
        except Exception as e:
            console.print(f"[red]✗ {description} - Error: {e}[/red]")
            self.errors.append(f"{description}: {str(e)}")
            return False
    
    def install_pip_packages(self) -> bool:
        """Install Python packages from requirements.txt."""
        if not self.requirements_file.exists():
            console.print(f"[red]✗ requirements.txt not found at {self.requirements_file}[/red]")
            self.errors.append("requirements.txt missing")
            return False
        
        console.print("\n[bold yellow]📦 STEP 1: Installing Python Packages[/bold yellow]")
        return self.run_command(
            [sys.executable, "-m", "pip", "install", "-r", str(self.requirements_file)],
            "Installing packages from requirements.txt"
        )
    
    def install_playwright_browsers(self) -> bool:
        """Install Playwright browser binaries."""
        console.print("\n[bold yellow]🌐 STEP 2: Installing Playwright Browsers[/bold yellow]")
        return self.run_command(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            "Installing Chromium browser for Playwright"
        )
    
    def preload_deepface_model(self) -> bool:
        """Pre-load DeepFace VGG-Face model."""
        console.print("\n[bold yellow]🧠 STEP 3: Pre-loading DeepFace Model[/bold yellow]")
        console.print("[cyan]⬇️  Downloading VGG-Face model (~500MB, may take time)...[/cyan]")
        
        try:
            from deepface import DeepFace
            
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                task = progress.add_task("Downloading model...", total=None)
                DeepFace.build_model("VGG-Face")
            
            console.print("[green]✅ DeepFace Model Ready[/green]")
            return True
            
        except ImportError:
            console.print("[red]✗ DeepFace not installed. Run pip install first.[/red]")
            self.errors.append("DeepFace import failed")
            return False
        except Exception as e:
            console.print(f"[red]✗ DeepFace model loading failed: {e}[/red]")
            self.errors.append(f"DeepFace: {str(e)}")
            return False
    
    def check_ffmpeg(self) -> bool:
        """Check if FFmpeg is installed on system."""
        console.print("\n[bold yellow]🎬 STEP 4: Checking FFmpeg Binary[/bold yellow]")
        
        try:
            result = subprocess.run(
                ["ffmpeg", "-version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.returncode == 0:
                version = result.stdout.split('\n')[0]
                console.print(f"[green]✓ FFmpeg found: {version}[/green]")
                return True
            else:
                raise Exception("FFmpeg not found")
                
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            console.print()
            console.print(Panel(
                "[bold red]⚠️  FFmpeg NOT FOUND![/bold red]\n\n"
                "[yellow]FFmpeg is REQUIRED for video processing.[/yellow]\n\n"
                "[white]INSTALLATION STEPS:[/white]\n"
                "[cyan]1. Download from: https://ffmpeg.org/download.html[/cyan]\n"
                "[cyan]2. Extract to a folder (e.g., C:\\ffmpeg)[/cyan]\n"
                "[cyan]3. Add to System PATH:[/cyan]\n"
                "   [dim]- Windows: System Properties → Environment Variables[/dim]\n"
                "   [dim]- Add C:\\ffmpeg\\bin to PATH variable[/dim]\n"
                "[cyan]4. Restart terminal and verify: ffmpeg -version[/cyan]",
                border_style="red",
                box=box.DOUBLE
            ))
            self.warnings.append("FFmpeg not installed - manual installation required")
            return False
    
    def setup_secrets_interactive(self) -> bool:
        """Interactive setup for API secrets."""
        console.print("\n[bold yellow]🔐 STEP 5: Configuring API Secrets[/bold yellow]")
        
        # Ensure api directory exists
        api_dir = self.secrets_file.parent
        api_dir.mkdir(exist_ok=True)
        
        # Load or create secrets
        if self.secrets_file.exists():
            with open(self.secrets_file, 'r', encoding='utf-8') as f:
                secrets = json.load(f)
            console.print("[green]✓ secrets.json found[/green]")
        else:
            console.print("[yellow]⚠ secrets.json not found, creating new...[/yellow]")
            secrets = {
                "GEMINI_API_KEY": "",
                "BING_U_COOKIE": "",
                "ACCOUNTS": {
                    "1": {"username": "", "proxy": "", "session_id": ""},
                    "2": {"username": "", "proxy": "", "session_id": ""},
                    "3": {"username": "", "proxy": "", "session_id": ""},
                    "4": {"username": "", "proxy": "", "session_id": ""},
                    "5": {"username": "", "proxy": "", "session_id": ""}
                }
            }
        
        # Check and prompt for missing keys
        updated = False
        
        # Gemini API Key
        if not secrets.get("GEMINI_API_KEY") or secrets["GEMINI_API_KEY"] == "":
            console.print("\n[cyan]📝 Gemini API Key Setup[/cyan]")
            console.print("[dim]Get your key from: https://makersuite.google.com/app/apikey[/dim]")
            gemini_key = console.input("[yellow]Enter your Gemini API key (or press ENTER to skip): [/yellow]").strip()
            
            if gemini_key:
                secrets["GEMINI_API_KEY"] = gemini_key
                updated = True
                console.print("[green]✓ Gemini API key saved[/green]")
            else:
                console.print("[yellow]⚠ Skipped Gemini API key (script generation will be disabled)[/yellow]")
        else:
            console.print(f"[green]✓ Gemini API key configured: {secrets['GEMINI_API_KEY'][:8]}...[/green]")
        
        # Bing Cookie
        if not secrets.get("BING_U_COOKIE") or len(secrets["BING_U_COOKIE"]) < 10:
            console.print("\n[cyan]🍪 Bing Cookie Setup[/cyan]")
            console.print("[dim]1. Go to: https://bing.com/create[/dim]")
            console.print("[dim]2. Login to your account[/dim]")
            console.print("[dim]3. Press F12 → Application → Cookies → bing.com[/dim]")
            console.print("[dim]4. Find '_U' cookie and copy its value[/dim]")
            bing_cookie = console.input("[yellow]Enter your Bing _U cookie (or press ENTER to skip): [/yellow]").strip()
            
            if bing_cookie:
                secrets["BING_U_COOKIE"] = bing_cookie
                updated = True
                console.print("[green]✓ Bing cookie saved[/green]")
            else:
                console.print("[yellow]⚠ Skipped Bing cookie (image generation will be disabled)[/yellow]")
        else:
            masked = secrets["BING_U_COOKIE"][:8] + "..." + secrets["BING_U_COOKIE"][-4:]
            console.print(f"[green]✓ Bing cookie configured: {masked}[/green]")
        
        # Save if updated
        if updated:
            with open(self.secrets_file, 'w', encoding='utf-8') as f:
                json.dump(secrets, f, indent=2, ensure_ascii=False)
            console.print(f"[green]✓ Secrets saved to {self.secrets_file}[/green]")
        
        return True
    
    def display_summary(self):
        """Display installation summary."""
        console.print()
        console.print(Panel.fit(
            "[bold cyan]🎯 INSTALLATION SUMMARY[/bold cyan]",
            border_style="cyan",
            box=box.DOUBLE
        ))
        
        if self.errors:
            console.print("\n[bold red]❌ ERRORS:[/bold red]")
            for i, error in enumerate(self.errors, 1):
                console.print(f"[red]{i}. {error}[/red]")
        
        if self.warnings:
            console.print("\n[bold yellow]⚠️  WARNINGS:[/bold yellow]")
            for i, warning in enumerate(self.warnings, 1):
                console.print(f"[yellow]{i}. {warning}[/yellow]")
        
        if not self.errors:
            console.print()
            console.print(Panel(
                "[bold green]✅ INSTALLATION COMPLETE![/bold green]\n\n"
                "[white]Next steps:[/white]\n"
                "[cyan]1. Run system check: python tools/system_check.py[/cyan]\n"
                "[cyan]2. Login to Dreamina: python tools/auth_manager.py[/cyan]\n"
                "[cyan]3. Run Genesis test: python core/orchestrator.py[/cyan]",
                border_style="green",
                box=box.DOUBLE
            ))
        else:
            console.print()
            console.print(Panel(
                "[bold red]❌ INSTALLATION INCOMPLETE[/bold red]\n\n"
                "[white]Fix errors above and run again:[/white]\n"
                "[cyan]python tools/install_dependencies.py[/cyan]",
                border_style="red",
                box=box.DOUBLE
            ))
    
    def run(self):
        """Execute full installation sequence."""
        console.print(Panel.fit(
            "[bold cyan]🚀 AEGIS PROTOCOL - AUTO-INSTALLER[/bold cyan]\n"
            "[dim]Complete system setup with dependencies and models[/dim]",
            border_style="cyan",
            box=box.DOUBLE
        ))
        
        # Step 1: Install Python packages
        self.install_pip_packages()
        
        # Step 2: Install Playwright browsers
        self.install_playwright_browsers()
        
        # Step 3: Pre-load DeepFace model
        self.preload_deepface_model()
        
        # Step 4: Check FFmpeg
        self.check_ffmpeg()
        
        # Step 5: Setup secrets
        self.setup_secrets_interactive()
        
        # Display summary
        self.display_summary()
        
        return len(self.errors) == 0


def main():
    """Main entry point."""
    installer = DependencyInstaller()
    
    try:
        success = installer.run()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        console.print("\n[yellow]⚠️  Installation interrupted by user[/yellow]")
        sys.exit(1)
    except Exception as e:
        console.print(f"\n[red]❌ Unexpected error: {e}[/red]")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
