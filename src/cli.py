from __future__ import annotations

import asyncio

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.agent.orchestrator import run_agent
from src.models import StatusLabel

app = typer.Typer(name="restaurant-status", help="Predict a restaurant's operating status.")
console = Console()

STATUS_COLORS = {
    StatusLabel.OPEN: "bold green",
    StatusLabel.LIKELY_OPEN: "green",
    StatusLabel.UNCERTAIN: "yellow",
    StatusLabel.LIKELY_CLOSED: "orange3",
    StatusLabel.CLOSED: "bold red",
}


@app.command()
def predict(
    name: str = typer.Argument(..., help="Restaurant name"),
    city: str = typer.Argument(..., help="City name"),
    output_json: bool = typer.Option(False, "--json", help="Output raw JSON"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show all evidence items"),
):
    """Predict whether a restaurant is currently open.

    Example: python -m src.cli "Bombay Canteen" "Mumbai"
    """
    result = asyncio.run(run_agent(name, city))

    if output_json:
        typer.echo(result.model_dump_json(indent=2))
        return

    color = STATUS_COLORS.get(result.status, "white")
    conf_pct = f"{result.confidence * 100:.0f}%"

    console.print(
        Panel(
            f"[{color}]{result.status.value}[/{color}]  confidence {conf_pct}\n\n"
            f"{result.reasoning}",
            title=f"[bold]{result.restaurant}[/bold] · {result.city}",
            expand=False,
        )
    )

    if result.low_evidence:
        console.print("[yellow]⚠ Low evidence — result may be unreliable.[/yellow]")

    if result.error:
        console.print(f"[red]Errors: {result.error}[/red]")

    evidence = result.evidence if verbose else result.evidence[:3]
    if evidence:
        table = Table(title="Evidence", show_lines=True)
        table.add_column("Source", style="cyan", no_wrap=True)
        table.add_column("Date")
        table.add_column("Signal")
        table.add_column("Snippet", max_width=60)

        for item in evidence:
            table.add_row(
                item.source,
                item.date or "—",
                item.signal,
                item.snippet[:120],
            )
        console.print(table)


if __name__ == "__main__":
    app()
