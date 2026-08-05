# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

import os
import json
from rich.console import Console

console = Console()

def setup_dreamina_cookies():
    console.print("[bold cyan]🍪 DREAMINA COOKIE SETUP[/bold cyan]")
    console.print("Paste your full Cookie header string from Dreamina (F12 -> Network -> request -> Cookie):")
    console.print("[dim]Press Enter, paste, then Enter again.[/dim]")
    
    cookie_string = input("\nCookie: ").strip()
    
    if not cookie_string:
        console.print("[red]No cookie provided![/red]")
        return
        
    # Create valid Playwright storage state format
    cookies = []
    
    for pair in cookie_string.split(';'):
        if '=' in pair:
            name, value = pair.strip().split('=', 1)
            cookies.append({
                "name": name,
                "value": value,
                "domain": ".dreamina.capcut.com",
                "path": "/",
                "secure": True
            })
            
    storage_state = {
        "cookies": cookies,
        "origins": []
    }
    
    # Save to file
    os.makedirs("auth/cookies", exist_ok=True)
    with open("auth/cookies/dreamina_1.json", "w") as f:
        json.dump(storage_state, f, indent=2)
        
    console.print(f"\n[green]✓ Saved {len(cookies)} cookies to auth/cookies/dreamina_1.json[/green]")
    console.print("[cyan]You are ready to run the test![/cyan]")

if __name__ == "__main__":
    setup_dreamina_cookies()
