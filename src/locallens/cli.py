"""Command-line interface for LocalLens v2.0 (iPhone -> Pen Drive / MacBook Rescue)."""

from __future__ import annotations

import shutil
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from locallens import __version__
from locallens.drives import ARCHIVE_FOLDER_NAME, build_macbook_destination, list_external_drives
from locallens.ios_device import (
    LocalFolderProvider,
    MediaSourceProvider,
    USBIPhoneProvider,
    probe_iphone_health,
)
from locallens.models import FilterMode
from locallens.vault import run_verified_offload, verify_vault_integrity
from locallens.web import create_app
from locallens.xray import analyze_source, compute_fit_plan

app = typer.Typer(
    name="freemyiphone",
    help="100% Offline iPhone -> USB 3.2 Pen Drive / MacBook Rescue & Storage X-Ray.",
    no_args_is_help=True,
    add_completion=False,
)


def _fmt_bytes(num_bytes: int | None) -> str:
    if num_bytes is None:
        return "-"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(val) < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit not in {"B", "KB"} else f"{int(val)} {unit}"
        val /= 1024.0
    return f"{val:.1f} TB"


def _version_cb(value: bool) -> None:
    if value:
        typer.echo(f"locallens {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", "-V", callback=_version_cb, is_eager=True),
    ] = False,
) -> None:
    """LocalLens CLI root."""


@app.command()
def devices() -> None:
    """Detect USB-connected iPhones and mounted USB Pen Drives."""
    console = Console()
    health = probe_iphone_health()
    batt_str = f"{health.battery_level}%" if health.battery_level is not None else "N/A"
    console.print(
        Panel(
            f"[bold]iPhone:[/bold] {health.name} ({health.model})\n"
            f"[bold]Status:[/bold] {health.speed_status}\n"
            f"[bold]Battery:[/bold] {batt_str}\n"
            f"[bold]iCloud Photos:[/bold] {'ON' if health.icloud_photos_enabled else 'OFF'}\n"
            f"[bold]MacBook Free:[/bold] {_fmt_bytes(health.macbook_free_bytes)}",
            title="LocalLens Device Health",
        )
    )

    drives = list_external_drives()
    table = Table(title="Detected USB Pen Drives & Destinations")
    table.add_column("Name", style="cyan")
    table.add_column("Archive Path", style="blue")
    table.add_column("Format", style="yellow")
    table.add_column("Free", style="green")
    for d in [*drives, build_macbook_destination()]:
        warn = " (!4GB limit)" if d.fat32_warning else ""
        table.add_row(
            d.name, str(d.archive_path), f"{d.filesystem}{warn}", _fmt_bytes(d.free_bytes)
        )
    console.print(table)


@app.command()
def xray(
    source: Annotated[
        Path | None,
        typer.Option("--source", "-s", help="Optional local folder (defaults to USB iPhone)."),
    ] = None,
) -> None:
    """Run Storage X-Ray (Photos vs Videos vs Live Photos + Year history)."""
    console = Console()
    provider: MediaSourceProvider = (
        LocalFolderProvider(source) if source is not None else USBIPhoneProvider()
    )
    report, _ = analyze_source(provider)

    console.print(
        Panel(
            f"[bold]Source:[/bold] {report.source_label}\n"
            f"[bold]Total Media:[/bold] {report.total_items} ({_fmt_bytes(report.total_bytes)})\n"
            f"[bold]Photos:[/bold] {report.photos_count} ({_fmt_bytes(report.photos_bytes)})\n"
            f"[bold]Videos:[/bold] {report.videos_count} ({_fmt_bytes(report.videos_bytes)})\n"
            f"[bold]Live Photos:[/bold] {report.live_photos_count} "
            f"({_fmt_bytes(report.live_photos_bytes)})",
            title="LocalLens Storage X-Ray",
        )
    )
    if report.years:
        yt = Table(title="Timeline by Year")
        yt.add_column("Year", style="cyan")
        yt.add_column("Items")
        yt.add_column("Size", style="green")
        for y in report.years:
            yt.add_row(str(y.year), str(y.count), _fmt_bytes(y.total_bytes))
        console.print(yt)


@app.command()
def offload(
    dest: Annotated[
        Path,
        typer.Option("--dest", "-d", help="Pen Drive mount (/Volumes/...) or MacBook folder."),
    ],
    source: Annotated[
        Path | None,
        typer.Option(
            "--source", "-s", help="Optional local source folder (defaults to USB iPhone)."
        ),
    ] = None,
    mode: Annotated[
        FilterMode,
        typer.Option("--mode", "-m", help="Selection mode (auto_fit, everything, big_videos)."),
    ] = FilterMode.AUTO_FIT,
) -> None:
    """Stream & verify media into YYYY/YYYY-MM/YYYY-MM-DD/{Photos,Videos,LivePhotos}."""
    console = Console()
    provider: MediaSourceProvider = (
        LocalFolderProvider(source) if source is not None else USBIPhoneProvider()
    )
    dest_resolved = dest.expanduser().resolve()
    archive_root = (
        dest_resolved
        if dest_resolved.name == ARCHIVE_FOLDER_NAME
        else (dest_resolved / ARCHIVE_FOLDER_NAME)
    )
    probe = dest_resolved if dest_resolved.exists() else Path.home()
    free_bytes = shutil.disk_usage(probe).free

    _, items = analyze_source(provider)
    plan = compute_fit_plan(items, mode=mode, dest_free_bytes=free_bytes)
    if not plan.fits_destination:
        console.print(
            "[bold red]Selection exceeds destination free space. Use --mode auto_fit.[/bold red]"
        )
        raise typer.Exit(code=1)

    progress = run_verified_offload(
        provider=provider,
        items=list(plan.selected_items),
        archive_root=archive_root,
        filter_mode=mode.value,
    )
    console.print(
        Panel(
            f"[bold]Archive:[/bold] {archive_root}\n"
            f"[bold]SHA-256 Verified:[/bold] {progress.verified_files} / {progress.total_files}\n"
            f"[bold]Resumed / Skipped:[/bold] {progress.skipped_already_verified}\n"
            f"[bold]Errors:[/bold] {progress.failed_files}",
            title="LocalLens Verified Offload Complete",
            border_style="green" if progress.failed_files == 0 else "red",
        )
    )
    if progress.failed_files:
        raise typer.Exit(code=1)


@app.command()
def verify(
    archive: Annotated[
        Path,
        typer.Argument(help="Path to LocalLens_Archive folder to re-verify SHA-256 hashes."),
    ],
) -> None:
    """Re-verify every SHA-256 hash stored in vault.db on a Pen Drive or MacBook archive."""
    console = Console()
    res = verify_vault_integrity(archive)
    healthy = bool(res["healthy"])
    missing_list = res["missing"]
    mismatch_list = res["mismatched"]
    missing_cnt = len(missing_list) if isinstance(missing_list, list) else 0
    mismatch_cnt = len(mismatch_list) if isinstance(mismatch_list, list) else 0
    console.print(
        Panel(
            f"[bold]Healthy:[/bold] {healthy}\n"
            f"[bold]Checked:[/bold] {res['total_checked']} | "
            f"[bold]Verified OK:[/bold] {res['verified_ok']}\n"
            f"[bold]Missing:[/bold] {missing_cnt} | "
            f"[bold]Mismatched:[/bold] {mismatch_cnt}",
            title="Vault SHA-256 Integrity Check",
            border_style="green" if healthy else "red",
        )
    )
    if not healthy:
        raise typer.Exit(code=1)


@app.command()
def serve(
    port: Annotated[
        int,
        typer.Option("--port", "-p", min=1024, max=65535, help="Localhost port."),
    ] = 8420,
    open_browser: Annotated[
        bool,
        typer.Option("--open/--no-open", help="Open the Apple Glass Dashboard in browser."),
    ] = False,
) -> None:
    """Launch the 100% offline Apple Liquid Glass LocalLens Dashboard on 127.0.0.1."""
    console = Console()
    url = f"http://127.0.0.1:{port}"
    console.print(
        f"[bold green]FreeMyiPhone v{__version__}[/bold green] running at "
        f"[bold cyan]{url}[/bold cyan] (100% offline, local-only)."
    )
    web_app = create_app()
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(web_app, host="127.0.0.1", port=port, log_level="warning")
