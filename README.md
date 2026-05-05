# Day 26 — CacheSim

**BUILDCORED ORCAS · Advanced Day**

> Simulate a two-level CPU cache (L1 + L2) with LRU eviction. Visualize every memory access as a color-coded grid. Watch hit rates climb or collapse in real time.

---

## What it does

CacheSim models a two-level cache hierarchy identical to what you'd find inside an ARM Cortex-M processor:

- **L1 cache** — small, fast. Checked first on every access.
- **L2 cache** — larger, slower. Checked on L1 miss.
- **Main memory** — the cold path. Every miss here costs cycles.

Each memory access is classified and color-coded:

| Color  | Symbol | Meaning |
|--------|--------|---------|
| 🟢 Green  | ● | L1 hit — data was in L1 |
| 🟠 Orange | ◐ | L2 hit — L1 missed, L2 had it |
| 🔴 Red    | ○ | Full miss — fetched from RAM |

The access log shows cycle count, address, outcome, and which line was evicted. Final report estimates Cortex-M cycle cost.

---

## Hardware concept

On a real ARM Cortex-M0+:

- **L1 hit** ≈ 1 cycle
- **L2 hit** ≈ 10 cycles
- **RAM miss** ≈ 100 cycles

A 50% miss rate doesn't mean 50% slower. It can mean **50× slower**. Firmware loops that thrash the cache spend most of their time stalled waiting for memory.

**LRU eviction policy** — Least Recently Used. The cache line that hasn't been touched the longest is the first one out when a new line needs to be loaded. This is the hardware default on most MCUs and the policy this sim implements exactly.

**Spatial locality** — programs tend to access nearby memory addresses. Sequential patterns exploit this perfectly.

**Temporal locality** — programs tend to access the same data again soon. Hotspot patterns exploit this perfectly.

---

## Built-in patterns explained

| Pattern | What it tests |
|---------|--------------|
| `sequential` | Best case — full spatial locality, should get high hit rate after warmup |
| `stride2` | Every-other-address — misses every stride, tests spatial locality limits |
| `hotspot` | 80/20 rule — small working set accessed repeatedly, good L1 hit rate |
| `thrash` | Designed to evict L1 on every access — worst case for small caches |
| `temporal` | Phase-based — working set changes, tests how fast cache adapts |
| `random` | Worst-case entropy — unpredictable, poor cache performance |

---

## CLI flags

| Flag | Default | Description |
|------|---------|-------------|
| `--pattern` | — | Built-in pattern name |
| `--addrs` | — | Comma-separated custom addresses |
| `--l1` | 8 | L1 cache size in lines |
| `--l2` | 32 | L2 cache size in lines |
| `--delay` | 0.12 | Seconds between accesses (0 = instant) |

---

## Common fixes

**All misses?**  
Your access range is larger than L2. Either shrink the address range in your pattern, or increase `--l2`.

**Thrash pattern not thrashing?**  
Your L1 is bigger than the stride. Make sure `--l1` is smaller than the number of unique addresses in the pattern.

**Rich grid slow?**  
Use `--delay 0.0` for instant playback, or reduce the number of addresses in your pattern.

**Eviction logic wrong?**  
LRU is maintained by `OrderedDict` — `move_to_end()` on hit, `popitem(last=False)` on eviction. If this looks wrong, add a `print(list(cache.l1.cache.keys()))` call after each access to trace the eviction queue.

---

## What I would do differently

- **Cache line size**: Real caches fetch entire cache lines (16–64 bytes), not single addresses. Adding a line-size parameter would make the spatial locality demo much more dramatic.
- **Set-associative cache**: Real L1/L2 are N-way set-associative, not fully-associative. Implementing a 4-way set-associative cache would add the conflict miss category.
- **FIFO / PLRU variants**: LRU is expensive in hardware. Adding Pseudo-LRU as an option would match what real Cortex-M caches actually implement.
- **Export to CSV**: Save the access log for analysis. Useful for the v2.0 bridge where we compare simulator predictions against real hardware traces.

---

## v2.0 bridge

In v2.0, you'll profile real memory access patterns on an ARM Cortex-M0+ using DWT (Data Watchpoint and Trace) registers — the hardware's built-in cycle counter and memory access tracer. You'll feed those traces back into this simulator and compare predicted hit rates against measured cycle costs. The delta between simulation and reality teaches you what this model gets wrong.

