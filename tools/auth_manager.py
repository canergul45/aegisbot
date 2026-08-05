# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
AEGIS PROTOCOL V3.1 - THE KEYMASTER
Multi-Account Authentication Manager for Dreamina (Jimeng)

Manages up to 5 Dreamina accounts with cookie-based authentication.
Provides interactive CLI for login/refresh of any account.
"""

import os
import sys
import asyncio
import random
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from playwright.async_api import async_playwright, Browser, BrowserContext
except ImportError:
    print("❌ Playwright not installed. Run: pip install playwright")
    sys.exit(1)

try:
    from playwright_stealth import stealth_async
    STEALTH_AVAILABLE = True
except ImportError:
    STEALTH_AVAILABLE = False

try:
    from fake_useragent import UserAgent
    FAKE_UA_AVAILABLE = True
except ImportError:
    FAKE_UA_AVAILABLE = False

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich import box

console = Console()


class AuthManager:
    """
    Manages authentication for multiple Dreamina accounts.
    Ensures cookie fingerprint matches the engine's stealth configuration.
    Uses CHAMELEON PROTOCOL for consistent fingerprinting.
    """
    
    DREAMINA_LOGIN_URL = "https://dreamina.capcut.com/"
    DREAMINA_DASHBOARD_URL = "https://dreamina.capcut.com/ai-tool/generate?type=video"
    COOKIE_DIR = "auth/cookies"
    MAX_ACCOUNTS = 5
    
    # Chameleon Protocol: Randomized viewports
    VIEWPORTS = [
        {'width': 1920, 'height': 1080},
        {'width': 1920, 'height': 1050},
        {'width': 1680, 'height': 1050},
        {'width': 1600, 'height': 900},
        {'width': 1536, 'height': 864},
        {'width': 1440, 'height': 900},
        {'width': 1366, 'height': 768},
    ]
    
    def __init__(self):
        """Initialize the authentication manager."""
        # Ensure cookie directory exists
        Path(self.COOKIE_DIR).mkdir(parents=True, exist_ok=True)
        
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
    
    def _generate_user_agent(self) -> str:
        """Generate realistic User-Agent using fake-useragent."""
        if FAKE_UA_AVAILABLE:
            try:
                ua = UserAgent(browsers=['chrome', 'firefox'], os=['windows', 'macos'])
                return ua.random
            except:
                pass
        
        # Fallback
        fallback = [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
        ]
        return random.choice(fallback)
    
    def scan_accounts(self) -> Dict[int, Dict]:
        """
        Scan for existing account cookies.
        
        Returns:
            Dictionary mapping account ID to account info
        """
        accounts = {}
        
        for account_id in range(1, self.MAX_ACCOUNTS + 1):
            cookie_path = os.path.join(self.COOKIE_DIR, f"dreamina_{account_id}.json")
            
            if os.path.exists(cookie_path):
                # Get file modification time
                mtime = os.path.getmtime(cookie_path)
                modified_dt = datetime.fromtimestamp(mtime)
                
                # Calculate time ago
                now = datetime.now()
                delta = now - modified_dt
                
                if delta.days > 0:
                    time_ago = f"{delta.days} day{'s' if delta.days > 1 else ''} ago"
                elif delta.seconds >= 3600:
                    hours = delta.seconds // 3600
                    time_ago = f"{hours} hour{'s' if hours > 1 else ''} ago"
                elif delta.seconds >= 60:
                    minutes = delta.seconds // 60
                    time_ago = f"{minutes} minute{'s' if minutes > 1 else ''} ago"
                else:
                    time_ago = "just now"
                
                accounts[account_id] = {
                    "status": "active",
                    "path": cookie_path,
                    "modified": time_ago,
                    "modified_dt": modified_dt
                }
            else:
                accounts[account_id] = {
                    "status": "missing",
                    "path": cookie_path,
                    "modified": "N/A",
                    "modified_dt": None
                }
        
        return accounts
    
    def display_dashboard(self, accounts: Dict[int, Dict]):
        """
        Display beautiful dashboard of all accounts.
        
        Args:
            accounts: Dictionary of account information
        """
        console.print()
        console.print(Panel.fit(
            "[bold cyan]🔐 THE KEYMASTER - MULTI-ACCOUNT DASHBOARD[/bold cyan]\n"
            "[white]Dreamina (Jimeng) Authentication Manager[/white]",
            border_style="cyan"
        ))
        console.print()
        
        # Create table
        table = Table(
            title="Account Status",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold magenta"
        )
        
        table.add_column("Account ID", style="cyan", justify="center", width=12)
        table.add_column("Status", justify="center", width=15)
        table.add_column("Last Modified", style="yellow", width=20)
        table.add_column("Cookie File", style="dim", width=25)
        
        # Add rows
        for account_id in range(1, self.MAX_ACCOUNTS + 1):
            info = accounts[account_id]
            
            if info["status"] == "active":
                status = "[green]✅ ACTIVE[/green]"
            else:
                status = "[red]❌ MISSING[/red]"
            
            table.add_row(
                f"Account {account_id}",
                status,
                info["modified"],
                f"dreamina_{account_id}.json"
            )
        
        console.print(table)
        console.print()
    
    def get_stealth_args(self) -> list:
        """
        Get browser launch arguments (MUST MATCH engine_dreamina.py).
        
        Returns:
            List of Chromium arguments
        """
        return [
            '--disable-blink-features=AutomationControlled',
            '--disable-dev-shm-usage',
            '--no-sandbox',
            '--disable-web-security',
            '--disable-features=IsolateOrigins,site-per-process',
            '--disable-infobars',
            '--window-size=1920,1080',
            '--start-maximized',
            '--disable-notifications',
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-popup-blocking',
        ]
    
    async def login_account(self, account_id: int) -> bool:
        """
        Launch browser and save authentication for specific account.
        
        Args:
            account_id: Account ID (1-5)
            
        Returns:
            True if successful, False otherwise
        """
        cookie_path = os.path.join(self.COOKIE_DIR, f"dreamina_{account_id}.json")
        
        console.print(Panel.fit(
            f"[bold green]🚀 LAUNCHING LOGIN SEQUENCE[/bold green]\n"
            f"[white]Account: {account_id}[/white]\n"
            f"[white]Target: {cookie_path}[/white]",
            border_style="green"
        ))
        
        try:
            # Launch browser with EXACT same stealth config as engine
            playwright = await async_playwright().start()
            
            # Use Chameleon Protocol
            user_agent = self._generate_user_agent()
            viewport = random.choice(self.VIEWPORTS)
            
            console.print(f"[cyan]→ Launching stealth browser...[/cyan]")
            console.print(f"[dim]User Agent: {user_agent[:60]}...[/dim]")
            console.print(f"[dim]Viewport: {viewport['width']}x{viewport['height']}[/dim]")
            
            self.browser = await playwright.chromium.launch(
                headless=False,  # MUST be visible for manual login
                args=self.get_stealth_args()
            )
            
            # Create context with EXACT same settings as engine
            context_options = {
                'user_agent': user_agent,
                'viewport': viewport,  # Randomized
                'locale': 'en-US',
                'timezone_id': 'America/New_York',
                'permissions': ['geolocation', 'notifications'],
            }
            
            self.context = await self.browser.new_context(**context_options)
            
            # Create page first
            page = await self.context.new_page()
            
            # Apply stealth if available (to page, not context)
            if STEALTH_AVAILABLE:
                try:
                    await stealth_async(page)
                    console.print("[green]✓ Stealth mode activated[/green]")
                except Exception as e:
                    console.print(f"[yellow]⚠ Stealth mode failed: {e}[/yellow]")
            
            await page.add_init_script("""
                // Override webdriver property
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });
                
                // Override plugins length
                Object.defineProperty(navigator, 'plugins', {
                    get: () => [1, 2, 3, 4, 5]
                });
                
                // Override languages
                Object.defineProperty(navigator, 'languages', {
                    get: () => ['en-US', 'en']
                });
                
                // Mock chrome runtime
                window.chrome = {
                    runtime: {}
                };
                
                // Override permissions
                const originalQuery = window.navigator.permissions.query;
                window.navigator.permissions.query = (parameters) => (
                    parameters.name === 'notifications' ?
                        Promise.resolve({ state: Notification.permission }) :
                        originalQuery(parameters)
                );
            """)
            
            console.print(f"[cyan]→ Navigating to Dreamina...[/cyan]")
            await page.goto(self.DREAMINA_LOGIN_URL, wait_until="networkidle", timeout=60000)
            
            # Wait for manual login
            console.print()
            console.print(Panel.fit(
                "[bold yellow]⏳ MANUAL LOGIN REQUIRED[/bold yellow]\n\n"
                "[white]INSTRUCTIONS:[/white]\n"
                "[cyan]1.[/cyan] [white]Log in to Dreamina in the browser window[/white]\n"
                "[cyan]2.[/cyan] [white]Complete any verification steps (SMS, email, etc.)[/white]\n"
                "[cyan]3.[/cyan] [white]Wait until you see the main dashboard/interface[/white]\n"
                "[cyan]4.[/cyan] [yellow]Press ENTER in this terminal when done[/yellow]\n\n"
                "[dim]Note: The browser will stay open. Don't close it manually.[/dim]",
                border_style="yellow"
            ))
            
            # Wait for user confirmation
            await asyncio.get_event_loop().run_in_executor(
                None, 
                input, 
                "\n✋ Press ENTER after completing login: "
            )
            
            # Verify we're logged in by checking URL or specific element
            current_url = page.url
            console.print(f"[cyan]→ Current URL: {current_url}[/cyan]")
            
            # Check if we're on dashboard or logged in area
            if "dreamina.capcut.com" in current_url or "capcut.com" in current_url:
                # Save authentication state
                console.print(f"[cyan]→ Saving authentication cookies...[/cyan]")
                await self.context.storage_state(path=cookie_path)
                
                console.print()
                console.print(Panel.fit(
                    f"[bold green]✅ SUCCESS![/bold green]\n\n"
                    f"[white]Account {account_id} authenticated successfully![/white]\n"
                    f"[white]Cookies saved to: {cookie_path}[/white]\n\n"
                    f"[green]You can now use this account with:[/green]\n"
                    f"[cyan]engine = DreaminaEngine(account_id={account_id})[/cyan]",
                    border_style="green"
                ))
                
                return True
            else:
                console.print(f"[red]✗ Login verification failed. URL doesn't match expected pattern.[/red]")
                return False
                
        except Exception as e:
            console.print(f"[red]✗ Login failed: {e}[/red]")
            import traceback
            traceback.print_exc()
            return False
            
        finally:
            # Cleanup
            if self.context:
                await self.context.close()
            if self.browser:
                await self.browser.close()
            
            console.print("[dim]Browser closed.[/dim]")
    
    async def interactive_menu(self):
        """Main interactive menu loop."""
        while True:
            # Scan accounts
            accounts = self.scan_accounts()
            
            # Display dashboard
            self.display_dashboard(accounts)
            
            # Show options
            console.print("[bold cyan]OPTIONS:[/bold cyan]")
            console.print("[white]• Enter account ID (1-5) to login/refresh[/white]")
            console.print("[white]• Enter 'q' or 'exit' to quit[/white]")
            console.print()
            
            # Get user input
            choice = Prompt.ask(
                "[bold yellow]Select account ID or action[/bold yellow]",
                default="q"
            ).lower().strip()
            
            # Handle quit
            if choice in ['q', 'quit', 'exit']:
                console.print("[cyan]👋 Goodbye, Keymaster![/cyan]")
                break
            
            # Handle account selection
            try:
                account_id = int(choice)
                
                if account_id < 1 or account_id > self.MAX_ACCOUNTS:
                    console.print(f"[red]✗ Invalid account ID. Must be 1-{self.MAX_ACCOUNTS}[/red]")
                    await asyncio.sleep(2)
                    continue
                
                # Check if account exists
                account_info = accounts[account_id]
                
                if account_info["status"] == "active":
                    # Ask for confirmation to refresh
                    console.print(f"[yellow]⚠ Account {account_id} is already active (last modified: {account_info['modified']})[/yellow]")
                    
                    refresh = Confirm.ask(
                        "[bold yellow]Do you want to refresh/re-login?[/bold yellow]",
                        default=False
                    )
                    
                    if not refresh:
                        continue
                
                # Perform login
                success = await self.login_account(account_id)
                
                if success:
                    console.print("\n[green]Press ENTER to continue...[/green]")
                    input()
                else:
                    console.print("\n[red]Press ENTER to continue...[/red]")
                    input()
                
            except ValueError:
                console.print(f"[red]✗ Invalid input: '{choice}'. Please enter a number (1-5) or 'q' to quit.[/red]")
                await asyncio.sleep(2)
            except KeyboardInterrupt:
                console.print("\n[cyan]👋 Goodbye, Keymaster![/cyan]")
                break


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

async def main():
    """Main function."""
    console.print()
    console.print(Panel.fit(
        "[bold magenta]🔐 THE KEYMASTER[/bold magenta]\n"
        "[white]Multi-Account Authentication Manager[/white]\n"
        "[dim]AEGIS PROTOCOL V3.1[/dim]",
        border_style="magenta"
    ))
    console.print()
    
    manager = AuthManager()
    
    try:
        await manager.interactive_menu()
    except KeyboardInterrupt:
        console.print("\n[cyan]👋 Goodbye, Keymaster![/cyan]")
    except Exception as e:
        console.print(f"[red]✗ Fatal error: {e}[/red]")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
