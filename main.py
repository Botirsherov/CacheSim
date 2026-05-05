"""
╔══════════════════════════════════════════════════════════╗
║         CACHESIM — Day 26 · BUILDCORED ORCAS            ║
║     Two-Level CPU Cache Simulator (L1 + L2 + LRU)       ║
╚══════════════════════════════════════════════════════════╝

Hardware concept: Cache hierarchy, spatial & temporal locality,
LRU eviction. On a Cortex-M MCU, a cache miss costs 10-100x
more cycles than a hit. This sim makes that pain visible.
"""

import sys
import time
import random
import argparse
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional

# ── Rich imports ──────────────────────────────────────────────────────────────
try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.text import Text
    from rich.columns import Columns
    from rich.live import Live
    from rich.layout import Layout
    from rich import box
    from rich.rule import Rule
    from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn
    RICH_AVAILABLE = True
except ImportError:
    print("ERROR: 'rich' not installed.")
    print("  Run: pip install rich numpy")
    sys.exit(1)

# ═════════════════════════════════════════════════════════════════════════════
# CACHE ENGINE
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0

    @property
    def total(self) -> int:
        return self.hits + self.misses

    @property
    def hit_rate(self) -> float:
        return (self.hits / self.total * 100) if self.total > 0 else 0.0

    @property
    def miss_rate(self) -> float:
        return 100.0 - self.hit_rate


class LRUCache:
    """
    LRU cache using OrderedDict.
    OrderedDict preserves insertion order; moving to end = most-recently-used.
    Eviction = pop from front (least-recently-used).
    """

    def __init__(self, size: int, name: str):
        self.size = size
        self.name = name
        self.cache: OrderedDict[int, int] = OrderedDict()  # addr -> cycle_loaded
        self.stats = CacheStats()

    def access(self, addr: int, cycle: int) -> tuple[bool, Optional[int]]:
        """
        Try to access addr. Returns (hit: bool, evicted_addr: Optional[int]).
        """
        evicted = None

        if addr in self.cache:
            # HIT — move to end (most recently used)
            self.cache.move_to_end(addr)
            self.stats.hits += 1
            return True, None
        else:
            # MISS
            self.stats.misses += 1
            if len(self.cache) >= self.size:
                # EVICT least-recently-used (front of OrderedDict)
                evicted, _ = self.cache.popitem(last=False)
                self.stats.evictions += 1
            self.cache[addr] = cycle
            return False, evicted

    def contains(self, addr: int) -> bool:
        return addr in self.cache

    @property
    def occupancy(self) -> int:
        return len(self.cache)


@dataclass
class AccessResult:
    addr: int
    cycle: int
    outcome: str          # "L1_HIT" | "L2_HIT" | "MISS"
    l1_evicted: Optional[int]
    l2_evicted: Optional[int]
    l1_occupancy: int
    l2_occupancy: int
    l1_hit_rate: float
    l2_hit_rate: float


class CacheHierarchy:
    """
    L1 (small, fast) → L2 (larger, slower) → Main Memory.
    Access flow:
      1. Check L1 → L1 HIT: done.
      2. L1 miss → check L2 → L2 HIT: load into L1, done.
      3. L2 miss → fetch from memory → load into L2, then L1.
    """

    def __init__(self, l1_size: int = 8, l2_size: int = 32):
        self.l1 = LRUCache(l1_size, "L1")
        self.l2 = LRUCache(l2_size, "L2")
        self.cycle = 0
        self.history: list[AccessResult] = []

    def access(self, addr: int) -> AccessResult:
        self.cycle += 1
        l1_evicted = None
        l2_evicted = None

        # ── L1 check ──────────────────────────────────────────────────────────
        l1_hit, l1_evicted = self.l1.access(addr, self.cycle)

        if l1_hit:
            outcome = "L1_HIT"
        else:
            # L1 miss → check L2
            l2_hit, l2_evicted = self.l2.access(addr, self.cycle)

            if l2_hit:
                outcome = "L2_HIT"
                # Data found in L2 — already loaded L1 via l1.access above
            else:
                # Full miss — fetch from memory, now in both caches
                outcome = "MISS"
                # L2 already loaded addr in l2.access; L1 loaded it in l1.access

        result = AccessResult(
            addr=addr,
            cycle=self.cycle,
            outcome=outcome,
            l1_evicted=l1_evicted,
            l2_evicted=l2_evicted,
            l1_occupancy=self.l1.occupancy,
            l2_occupancy=self.l2.occupancy,
            l1_hit_rate=self.l1.stats.hit_rate,
            l2_hit_rate=self.l2.stats.hit_rate,
        )
        self.history.append(result)
        return result


# ═════════════════════════════════════════════════════════════════════════════
# ACCESS PATTERN GENERATORS
# ═════════════════════════════════════════════════════════════════════════════

PATTERNS = {
    "sequential":    "0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15",
    "stride2":       "0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30",
    "hotspot":       "0,1,2,0,1,2,0,1,2,3,4,5,0,1,2,6,7,8,0,1",
    "thrash":        "0,8,16,24,0,8,16,24,0,8,16,24,0,8,16,24,0,8",
    "temporal":      "0,1,2,3,0,1,2,3,4,5,6,7,4,5,6,7,0,1,2,3",
    "random":        None,  # generated at runtime
}


def parse_pattern(pattern_str: str) -> list[int]:
    """Parse comma-separated address list."""
    try:
        addrs = [int(x.strip()) for x in pattern_str.split(",") if x.strip()]
        if not addrs:
            raise ValueError("Empty pattern")
        if len(addrs) < 10:
            raise ValueError(f"Need at least 10 accesses, got {len(addrs)}")
        return addrs
    except ValueError as e:
        print(f"[red]Pattern error: {e}[/red]")
        sys.exit(1)


# ═════════════════════════════════════════════════════════════════════════════
# RICH DISPLAY ENGINE
# ═════════════════════════════════════════════════════════════════════════════

console = Console()

OUTCOME_COLOR = {
    "L1_HIT": "bright_green",
    "L2_HIT": "dark_orange",
    "MISS":    "bright_red",
}

OUTCOME_SYMBOL = {
    "L1_HIT": "●",
    "L2_HIT": "◐",
    "MISS":    "○",
}

OUTCOME_LABEL = {
    "L1_HIT": "L1 HIT",
    "L2_HIT": "L2 HIT",
    "MISS":   "  MISS",
}


def render_grid(history: list[AccessResult], cols: int = 20) -> Text:
    """
    Color-coded access grid.
    Green = L1 hit, Orange = L2 hit, Red = miss.
    """
    text = Text()
    for i, r in enumerate(history):
        color = OUTCOME_COLOR[r.outcome]
        sym = OUTCOME_SYMBOL[r.outcome]
        text.append(f" {sym} ", style=f"bold {color}")
        if (i + 1) % cols == 0:
            text.append("\n")
    return text


def render_stat_bar(value: float, width: int = 30, color: str = "green") -> Text:
    """ASCII progress bar for hit rate."""
    filled = int(value / 100 * width)
    bar = "█" * filled + "░" * (width - filled)
    text = Text()
    text.append(f"[{bar}] ", style=color)
    text.append(f"{value:5.1f}%", style=f"bold {color}")
    return text


def render_cache_state(cache: LRUCache, max_show: int = 16) -> Text:
    """Show current LRU cache contents (MRU → LRU order)."""
    text = Text()
    addrs = list(reversed(list(cache.cache.keys())))  # MRU first
    shown = addrs[:max_show]
    for i, addr in enumerate(shown):
        age_label = "MRU" if i == 0 else ("LRU" if i == len(shown) - 1 else f"  {i:2d}")
        text.append(f"  [{age_label}] ", style="dim")
        text.append(f"0x{addr:04X}", style="bold cyan")
        text.append("\n")
    if len(addrs) > max_show:
        text.append(f"  ... +{len(addrs) - max_show} more\n", style="dim")
    if not addrs:
        text.append("  (empty)\n", style="dim italic")
    return text


def render_access_log(history: list[AccessResult], last_n: int = 15) -> Table:
    """Recent access log table."""
    table = Table(
        box=box.SIMPLE_HEAD,
        show_header=True,
        header_style="bold dim",
        padding=(0, 1),
    )
    table.add_column("CYC", style="dim", width=4, justify="right")
    table.add_column("ADDR", width=6, justify="right")
    table.add_column("OUTCOME", width=9)
    table.add_column("L1%", width=7, justify="right")
    table.add_column("L2%", width=7, justify="right")
    table.add_column("EVICT", width=8, justify="right")

    for r in history[-last_n:]:
        color = OUTCOME_COLOR[r.outcome]
        label = OUTCOME_LABEL[r.outcome]
        evict_str = ""
        if r.l1_evicted is not None:
            evict_str = f"0x{r.l1_evicted:04X}"
        elif r.l2_evicted is not None:
            evict_str = f"~0x{r.l2_evicted:04X}"

        table.add_row(
            str(r.cycle),
            f"0x{r.addr:04X}",
            Text(label, style=f"bold {color}"),
            f"{r.l1_hit_rate:5.1f}%",
            f"{r.l2_hit_rate:5.1f}%",
            Text(evict_str, style="yellow") if evict_str else Text("—", style="dim"),
        )
    return table


def render_summary(cache: CacheHierarchy) -> Panel:
    """Final summary panel."""
    l1 = cache.l1.stats
    l2 = cache.l2.stats
    total = len(cache.history)

    l1_hits  = sum(1 for r in cache.history if r.outcome == "L1_HIT")
    l2_hits  = sum(1 for r in cache.history if r.outcome == "L2_HIT")
    misses   = sum(1 for r in cache.history if r.outcome == "MISS")

    text = Text()
    text.append("\n  FINAL REPORT\n\n", style="bold white")

    text.append(f"  Total accesses : ", style="dim")
    text.append(f"{total}\n", style="bold white")

    text.append(f"\n  L1 hits  : ", style="dim")
    text.append(f"{l1_hits:4d}  ", style="bold bright_green")
    text.append(render_stat_bar(l1.hit_rate, 25, "bright_green"))
    text.append("\n")

    text.append(f"  L2 hits  : ", style="dim")
    text.append(f"{l2_hits:4d}  ", style="bold dark_orange")
    text.append(render_stat_bar(
        (l2_hits / total * 100) if total > 0 else 0, 25, "dark_orange"
    ))
    text.append("\n")

    text.append(f"  Misses   : ", style="dim")
    text.append(f"{misses:4d}  ", style="bold bright_red")
    text.append(render_stat_bar(
        (misses / total * 100) if total > 0 else 0, 25, "bright_red"
    ))
    text.append("\n\n")

    text.append(f"  L1 evictions : {l1.evictions}\n", style="dim")
    text.append(f"  L2 evictions : {l2.evictions}\n", style="dim")

    # Cortex-M cycle cost estimate
    cycles = l1_hits * 1 + l2_hits * 10 + misses * 100
    optimal = total * 1
    overhead = cycles - optimal
    text.append(f"\n  ── Cortex-M Cycle Cost Estimate ──────────────\n", style="dim")
    text.append(f"  Estimated cycles  : {cycles:,}\n", style="yellow")
    text.append(f"  Optimal (all hit) : {optimal:,}\n", style="dim")
    text.append(f"  Cache penalty     : {overhead:,} extra cycles\n", style="bold red" if overhead > 0 else "bold green")
    text.append(f"  Efficiency        : {optimal/cycles*100:.1f}%\n\n", style="bold white")

    return Panel(text, title="[bold white]▸ CACHESIM RESULTS[/bold white]",
                 border_style="bright_white", padding=(0, 1))


# ═════════════════════════════════════════════════════════════════════════════
# INTERACTIVE MODE
# ═════════════════════════════════════════════════════════════════════════════

def interactive_menu() -> tuple[list[int], int, int]:
    """Let user pick pattern and cache sizes interactively."""
    console.print()
    console.print(Panel(
        "[bold bright_green]CACHESIM[/bold bright_green] — Two-Level CPU Cache Simulator\n"
        "[dim]L1 (fast, small) → L2 (slower, larger) → RAM[/dim]",
        border_style="bright_green",
        title="[bold]▸ BUILDCORED ORCAS · Day 26[/bold]",
    ))

    # Pattern selection
    console.print("\n[bold]Choose a memory access pattern:[/bold]\n")
    pattern_list = list(PATTERNS.keys())
    for i, name in enumerate(pattern_list):
        desc = {
            "sequential": "0,1,2,3,… — best case, great locality",
            "stride2":    "0,2,4,6,… — skips every other address",
            "hotspot":    "80% time on 20% of addresses",
            "thrash":     "designed to evict L1 every access",
            "temporal":   "working set reused across phases",
            "random":     "random addresses (worst case)",
        }
        console.print(f"  [{i+1}] [cyan]{name:<12}[/cyan]  {desc[name]}")

    console.print(f"  [7] [yellow]custom[/yellow]      enter your own comma-separated addresses")
    console.print()

    while True:
        choice = console.input("[bold green]▸ Pattern [1-7]: [/bold green]").strip()
        if choice in [str(i) for i in range(1, 8)]:
            idx = int(choice) - 1
            break
        console.print("[red]Invalid choice[/red]")

    if idx < 6:
        name = pattern_list[idx]
        if PATTERNS[name] is None:
            # random
            n = 30
            addr_range = 24
            addrs = [random.randint(0, addr_range - 1) for _ in range(n)]
            console.print(f"[dim]Generated {n} random addresses in range [0, {addr_range})[/dim]")
        else:
            addrs = parse_pattern(PATTERNS[name])
    else:
        raw = console.input("[bold green]▸ Enter addresses (e.g. 0,1,2,3,0,1,2,4): [/bold green]")
        addrs = parse_pattern(raw)

    # Cache sizes
    console.print()
    console.print("[bold]Cache configuration:[/bold]")
    console.print("[dim](Press Enter for defaults: L1=8 lines, L2=32 lines)[/dim]\n")

    l1_raw = console.input("[bold green]▸ L1 cache size (lines) [8]: [/bold green]").strip()
    l2_raw = console.input("[bold green]▸ L2 cache size (lines) [32]: [/bold green]").strip()

    l1_size = int(l1_raw) if l1_raw.isdigit() else 8
    l2_size = int(l2_raw) if l2_raw.isdigit() else 32

    if l1_size >= l2_size:
        console.print("[yellow]Warning: L1 ≥ L2 size is unrealistic. Defaulting to 8/32.[/yellow]")
        l1_size, l2_size = 8, 32

    return addrs, l1_size, l2_size


# ═════════════════════════════════════════════════════════════════════════════
# MAIN SIMULATION RUNNER
# ═════════════════════════════════════════════════════════════════════════════

def run_simulation(addrs: list[int], l1_size: int, l2_size: int, delay: float = 0.12):
    """Run the simulation with live rich display."""
    cache = CacheHierarchy(l1_size=l1_size, l2_size=l2_size)

    console.print()
    console.print(Rule(f"[bold]Simulating {len(addrs)} accesses · L1={l1_size} L2={l2_size}[/bold]"))
    console.print()

    # Legend
    legend = Text()
    legend.append("  ● L1 HIT  ", style="bold bright_green")
    legend.append("◐ L2 HIT  ", style="bold dark_orange")
    legend.append("○ MISS  ", style="bold bright_red")
    legend.append("  │  ", style="dim")
    legend.append("Access grid (each cell = one memory read)", style="dim")
    console.print(legend)
    console.print()

    # Live display loop
    with Live(console=console, refresh_per_second=10) as live:
        for addr in addrs:
            result = cache.access(addr)
            time.sleep(delay)

            # Build live layout
            layout = Table.grid(padding=1)
            layout.add_column(width=50)
            layout.add_column(width=30)

            # Left: grid + log
            left = Table.grid()
            left.add_row(Panel(
                render_grid(cache.history),
                title="[bold]ACCESS GRID[/bold]",
                border_style="dim",
                subtitle=f"[dim]{len(cache.history)}/{len(addrs)} accesses[/dim]",
            ))
            left.add_row(render_access_log(cache.history))

            # Right: live stats
            right_text = Text()
            right_text.append("\n  L1 Cache\n", style="bold bright_green")
            right_text.append(f"  Size: {cache.l1.occupancy}/{l1_size} lines\n", style="dim")
            right_text.append("  Hit rate: ", style="dim")
            right_text.append(render_stat_bar(cache.l1.stats.hit_rate, 15, "bright_green"))
            right_text.append("\n\n")

            right_text.append("  L2 Cache\n", style="bold dark_orange")
            right_text.append(f"  Size: {cache.l2.occupancy}/{l2_size} lines\n", style="dim")
            right_text.append("  Hit rate: ", style="dim")
            right_text.append(render_stat_bar(cache.l2.stats.hit_rate, 15, "dark_orange"))
            right_text.append("\n\n")

            right_text.append("  Last access\n", style="bold white")
            c = OUTCOME_COLOR[result.outcome]
            right_text.append(f"  0x{result.addr:04X} → ", style="dim")
            right_text.append(f"{OUTCOME_LABEL[result.outcome]}\n", style=f"bold {c}")

            if result.l1_evicted is not None:
                right_text.append(f"  evicted 0x{result.l1_evicted:04X} from L1\n", style="yellow")
            if result.l2_evicted is not None:
                right_text.append(f"  evicted 0x{result.l2_evicted:04X} from L2\n", style="yellow dim")

            right_text.append(f"\n  Cycle: {result.cycle}\n", style="dim")

            right_panel = Panel(right_text, title="[bold]LIVE STATS[/bold]",
                                border_style="dim", padding=(0, 0))

            layout.add_row(left, right_panel)
            live.update(layout)

    # Final summary
    console.print()
    console.print(render_summary(cache))

    # Cache state at end
    console.print()
    cols = Columns([
        Panel(render_cache_state(cache.l1), title="[bold bright_green]L1 Final State[/bold bright_green]",
              border_style="bright_green"),
        Panel(render_cache_state(cache.l2), title="[bold dark_orange]L2 Final State[/bold dark_orange]",
              border_style="dark_orange"),
    ])
    console.print(cols)
    console.print()


# ═════════════════════════════════════════════════════════════════════════════
# CLI ENTRY POINT
# ═════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="CacheSim — Two-Level CPU Cache Simulator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python cachesim.py                          # interactive menu
  python cachesim.py --pattern hotspot        # built-in pattern
  python cachesim.py --addrs 0,1,2,0,1,2,3   # custom addresses
  python cachesim.py --pattern thrash --l1 4 --l2 16
  python cachesim.py --pattern random --delay 0.05

Built-in patterns: sequential, stride2, hotspot, thrash, temporal, random
        """,
    )
    parser.add_argument("--addrs",   type=str,   help="Comma-separated memory addresses")
    parser.add_argument("--pattern", type=str,   choices=list(PATTERNS.keys()), help="Built-in pattern name")
    parser.add_argument("--l1",      type=int,   default=8,    help="L1 cache size in lines (default: 8)")
    parser.add_argument("--l2",      type=int,   default=32,   help="L2 cache size in lines (default: 32)")
    parser.add_argument("--delay",   type=float, default=0.12, help="Seconds between accesses (default: 0.12)")
    args = parser.parse_args()

    if args.addrs:
        addrs = parse_pattern(args.addrs)
        run_simulation(addrs, args.l1, args.l2, args.delay)
    elif args.pattern:
        if PATTERNS[args.pattern] is None:
            addrs = [random.randint(0, 23) for _ in range(30)]
        else:
            addrs = parse_pattern(PATTERNS[args.pattern])
        run_simulation(addrs, args.l1, args.l2, args.delay)
    else:
        # Interactive
        addrs, l1_size, l2_size = interactive_menu()
        run_simulation(addrs, l1_size, l2_size)


if __name__ == "__main__":
    main()