"""
src/utils/table_utils.py

Minimal, elegant terminal table rendering using Rich.
"""

import pandas as pd
from rich import box
from rich.console import Console
from rich.table import Table

console = Console()


def print_df_table(
    df: pd.DataFrame,
    title: str | None = None,
    empty_message: str = "No data available.",
) -> None:
    """Renders a pandas DataFrame as a clean Rich terminal table."""
    if df.empty:
        console.print(f"[yellow]{empty_message}[/yellow]")
        return

    table = Table(
        title=title,
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
        title_style="bold white",
        padding=(0, 1),
    )

    for col in df.columns:
        header_label = str(col).replace("_", " ").title()
        justify = "right" if pd.api.types.is_numeric_dtype(df[col]) else "left"
        is_identifier = col in (
            "player_name",
            "team_abbrev",
            "position",
            "season",
            "opponents",
            "dates",
        )
        table.add_column(
            header_label,
            justify=justify,
            no_wrap=is_identifier,
            overflow="fold",
        )

    for _, row in df.iterrows():
        formatted_values = []
        for val in row.values:
            if isinstance(val, float):
                formatted_values.append(
                    f"{val:.2f}" if abs(val) < 100 else f"{val:.1f}"
                )
            elif val is None or pd.isna(val):
                formatted_values.append("-")
            else:
                formatted_values.append(str(val))
        table.add_row(*formatted_values)

    console.print(table)
