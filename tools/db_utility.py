# =====================================================================
#  Project: Enterprise Modular Standard
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================
"""
AEGIS PROTOCOL V3.1 - DATABASE UTILITY
Helper script to add test scenes to the database for orchestrator testing
"""

import sys
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.database import init_database
from rich.console import Console
from rich.panel import Panel

console = Console()


def add_test_scenes():
    """Add sample test scenes to the database."""
    
    db = init_database()
    cursor = db.cursor()
    
    # Sample scenes
    test_scenes = [
        {
            'episode_number': 1,
            'scene_number': 1,
            'character_name': 'Neo',
            'prompt': 'A mysterious hacker sitting in a dark room illuminated only by multiple computer screens showing green code',
            'image_path': 'output/2_approved_images/scene1.png',
            'status': 'PENDING'
        },
        {
            'episode_number': 1,
            'scene_number': 2,
            'character_name': 'Trinity',
            'prompt': 'A warrior woman in leather jacket leaping between rooftops at night in a cyberpunk city',
            'image_path': 'output/2_approved_images/scene2.png',
            'status': 'PENDING'
        },
        {
            'episode_number': 1,
            'scene_number': 3,
            'character_name': 'Morpheus',
            'prompt': 'A wise mentor figure standing in a zen garden at sunset, wearing dark glasses and a long coat',
            'image_path': 'output/2_approved_images/scene3.png',
            'status': 'PENDING'
        },
        {
            'episode_number': 1,
            'scene_number': 4,
            'character_name': 'Agent Smith',
            'prompt': 'A menacing figure in a black suit and sunglasses standing in the middle of a busy street as crowds part around him',
            'image_path': 'output/2_approved_images/scene4.png',
            'status': 'PENDING'
        },
        {
            'episode_number': 1,
            'scene_number': 5,
            'character_name': 'Neo',
            'prompt': 'The protagonist discovering glowing matrix code flowing through his hands in a moment of revelation',
            'image_path': 'output/2_approved_images/scene5.png',
            'status': 'PENDING'
        }
    ]
    
    console.print()
    console.print(Panel.fit(
        "[bold cyan]📝 ADDING TEST SCENES TO DATABASE[/bold cyan]\n"
        f"[white]Inserting {len(test_scenes)} sample scenes...[/white]",
        border_style="cyan"
    ))
    console.print()
    
    # Clear existing PENDING scenes (optional)
    clear = input("Clear existing PENDING scenes first? (y/n): ").lower()
    if clear == 'y':
        cursor.execute("DELETE FROM scenes WHERE status = 'PENDING'")
        db.commit()
        console.print("[yellow]✓ Cleared existing PENDING scenes[/yellow]")
    
    # Insert test scenes
    for scene in test_scenes:
        cursor.execute("""
            INSERT INTO scenes (
                episode_number, scene_number, character_name, 
                prompt, image_path, status
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            scene['episode_number'],
            scene['scene_number'],
            scene['character_name'],
            scene['prompt'],
            scene['image_path'],
            scene['status']
        ))
    
    db.commit()
    
    console.print(f"[green]✓ Added {len(test_scenes)} test scenes to database[/green]")
    console.print()
    console.print("[cyan]You can now run:[/cyan]")
    console.print("  [white]python core/orchestrator.py[/white]")
    console.print()


def view_scenes():
    """View all scenes in the database."""
    
    db = init_database()
    cursor = db.cursor()
    
    cursor.execute("""
        SELECT scene_id, episode_number, scene_number, 
               character_name, status, prompt
        FROM scenes
        ORDER BY episode_number, scene_number
    """)
    
    scenes = cursor.fetchall()
    
    console.print()
    console.print(Panel.fit(
        "[bold cyan]📋 DATABASE SCENES[/bold cyan]",
        border_style="cyan"
    ))
    console.print()
    
    if not scenes:
        console.print("[yellow]No scenes found in database[/yellow]")
        return
    
    for scene in scenes:
        scene_id, ep, num, char, status, prompt = scene
        
        status_color = {
            'PENDING': 'yellow',
            'APPROVED': 'green',
            'REJECTED': 'red',
            'PROCESSING': 'cyan'
        }.get(status, 'white')
        
        console.print(f"[bold]Scene {ep}-{num}[/bold] (ID: {scene_id})")
        console.print(f"  Character: [cyan]{char}[/cyan]")
        console.print(f"  Status: [{status_color}]{status}[/{status_color}]")
        console.print(f"  Prompt: [dim]{prompt[:80]}...[/dim]")
        console.print()


def main():
    """Main menu."""
    console.print()
    console.print(Panel.fit(
        "[bold magenta]AEGIS DATABASE UTILITY[/bold magenta]\n"
        "[white]Scene Management[/white]",
        border_style="magenta"
    ))
    console.print()
    
    console.print("[white]1. Add test scenes[/white]")
    console.print("[white]2. View all scenes[/white]")
    console.print("[white]3. Exit[/white]")
    console.print()
    
    choice = input("Select option: ").strip()
    
    if choice == "1":
        add_test_scenes()
    elif choice == "2":
        view_scenes()
    elif choice == "3":
        console.print("[cyan]Goodbye![/cyan]")
    else:
        console.print("[red]Invalid choice[/red]")


if __name__ == "__main__":
    main()
