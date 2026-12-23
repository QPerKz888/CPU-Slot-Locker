# Slot Lock — CPU Slot Locker

🌐 [中文](README.zh-cn.md) · **English** · [Русский](README.ru.md)

Tested on 2× Xeon E5-2686 v4 (72 logical cores). Assigns and locks the
**Strata engine / Unsloth llama engine** to a whole physical CPU (socket),
taking each process over the moment it appears and re-pinning every second.

> **TL;DR** — On any Windows box with **>64 logical processors** (dual socket, EPYC,
> Threadripper…), Task Manager's "Set affinity" fails with *Access denied* once a process
> spans processor groups, and llama.cpp's `--cpu-mask` explicitly doesn't support >64 CPUs
> on Windows. This tool pins whole engines to a physical CPU (NUMA node = processor group)
> by calling `SetProcessGroupAffinity` (kernelbase) on the live process — the kernel then
> relocates all threads and unlocks per-thread group APIs, which we re-enforce every second.
> Zero dependencies (Python stdlib + ctypes), web UI with GSAP, trilingual interface (中文/English/Русский).
> Win7+. Works on Intel & AMD.

## Who has this disease? (other CPUs?)

Yes — it is a flaw of the **Windows processor-group mechanism itself, independent of CPU brand or generation** (since Win7 / Server 2008R2):

| Machine | Logical cores | Notes |
|---|---|---|
| Consumer ≤64 threads (e.g. 5950X/9950X) | ≤64 | "Access denied" cannot occur; this tool degrades to a plain affinity setter, still with auto take-over & locking |
| Dual Xeon, Xeon W, EPYC, Threadripper(-PRO), … | >64 | **Same disease, same cure**: group wall + confinement wall + thread-API lock are identical |
| Single NUMA node with >64 threads (big-core EPYC, NPS4, …) | >64 | One socket spans two groups; the tool warns at startup and uses the primary group (multi-group mode is possible) |
| Linux | any | No processor groups, immune; this tool is not applicable |

## Quick start

**Option 1: SlotLock.exe (recommended, no Python needed)**

1. Download `SlotLock.exe` from Releases (or build it per "Building the exe" below), drop it in any folder, double-click → accept UAC → your browser opens `http://127.0.0.1:8757`.
2. It runs as a standalone background process: no terminal/IDE dependency; logs go to `logs\slotlock.log` next to the exe, settings persist in `config.json`.
3. Double-clicking again while running = just re-open the UI (single-instance mutex; a second copy never starts).
4. Autostart at logon (optional, runs with highest privileges, no UAC prompt): `SlotLock.exe --autostart`; undo with `--no-autostart`.
5. Emergency stop: `SlotLock.exe --pause` instantly halts **all** pinning (manual "Apply now" included) — the escape hatch if locking ever interferes with an engine's startup. Restore with `SlotLock.exe --resume` or the "Master lock" switch in the UI.
6. Stop: kill `SlotLock.exe` in Task Manager, or send `POST /api/shutdown`.

**Option 2: from source**

Double-click `启动控制器.bat` (requires Python 3.8+; elevation is requested automatically). Closing the window stops it.

**UI**: one card per engine — click `CPU 0 / CPU 1` to assign and apply instantly; the golden center button = **one-click swap**. An engine that isn't running shows "Idle" and gets taken over ≤1 s after it starts.

**Interface language**: top-right 中文 / EN / Рус switcher (history entries in the event stream are re-translated live). First run follows the browser language; your choice is remembered both in the browser and in `config.json` (`lang`), so other browsers follow too. Built-in engine display names localize as well (`Strata 引擎 / Strata Engine / Движок Strata`); a custom `label` set in `config.json` is shown verbatim in every language.

## GPU affinity (NVIDIA)

On dual-socket boxes the #1 silent slowdown is an engine pinned to CPU0 while its assigned GPUs hang off CPU1 (or span both sockets): every token crosses the inter-socket CPU bus (UPI/QPI). Slot Lock reads NVIDIA GPUs via `nvidia-smi` (`--query-gpu` + `--query-compute-apps`), finds which socket each GPU sits on, and shows a chip on each engine card:

- ✓ green — the engine's GPUs are on its pinned socket;
- ⚠ amber — GPUs are on the other socket → one click **Adopt** moves the engine to the GPU side;
- ⚠ amber — the engine's GPUs span *both* sockets → exactly the "GPU selection straddles CPU0+CPU1" scenario: the chip tells you to consolidate the model onto GPUs of one side.

Socket attribution method: each PCI device's `DEVPKEY_Device_LocationPaths` starts with `PCIROOT(<base>)`, i.e. its PCIe root complex bus window; windows sorted ascending map to NUMA nodes sorted ascending (x86 firmware assigns bus windows in `_PXM`/socket order — verified on this board: `PCIROOT(0)`↔NUMA0, `PCIROOT(80)`↔NUMA1). It is advisory heuristics, clearly labelled in the UI tooltip. No NVIDIA driver / no NVIDIA GPUs → the chips silently disappear (zero overhead).

**Trust your benchmark over the heuristic.** On this board every authoritative source for GPU↔NUMA is dead (NVML `GetMemoryAffinity` → NOT_SUPPORTED on Windows, WMI system-node classes empty, `nvidia-smi topo` unsupported, ACPI proximity keys absent) — so the mapping above is firmware-convention inference, not a measurement. If your own A/B says the other side is faster, tick **GPU-side mapping is inverted** in Settings: every hint flips within 5 s, no restart needed. Two caveats for a fair A/B:
1. **Restart the engine after moving it.** `SetProcessGroupAffinity` relocates threads but *not* already-allocated pages — a model mapped before the move keeps being read from the old socket's RAM (first-touch locality), which can make the "wrong" side look faster. Move → restart → measure.
2. Compare like-for-like: same prompt, same batch, warm up first, run each side twice and take the better of each.

## Master lock switch (escape hatch)

Rare but real: some engines are sensitive to affinity changes during initialization and may fail to start while being pinned. The header **Master lock** checkbox (UI) or `SlotLock.exe --pause` / `--resume` (CLI) freezes *every* pinning action instantly — watcher, re-pin ticks and manual Apply alike — while the UI keeps monitoring normally. Additionally `startup_grace_ms` delays the first pin of a freshly seen process (default 0; e.g. 2000 lets CUDA/thread pools finish init first).

## All-cores mode (dual socket)

Running one engine solo and want it to eat *all 72 logical cores* instead of one socket's 36? Each engine card has an **ALL** chip. On: threads are spread round-robin across both processor groups (`thread i → group i % N`), re-pinned every second — the same machinery as normal pinning, just with a different placement table. Off (or clicking CPU0/CPU1): back to single-side pinning.

Key facts, all measured on this board 2026-12-17:
- **No restart-order problem, ever.** External `SetThreadGroupAffinity` can move threads across groups at any time, even while the process is group-confined to one socket. Toggling ALL works on *already running* engines — no launch shim, no IFEO registry edit, no restart.
- A "multi-group creation privilege" attribute **does not exist** in Windows: the documented `PROC_THREAD_ATTRIBUTE_GROUP_AFFINITY` takes a single `GROUP_AFFINITY` and merely picks the main thread's birth group. (The old IFEO-shim idea in earlier drafts of this README was based on a myth — measured dead.)
- Cross-socket cost is real: threads on CPU1 touching model pages first-touched on CPU0 pay UPI latency, and GPU traffic from the "wrong-side" threads crosses sockets. ALL mode is for **aggregate throughput/concurrency of a single engine**, not for latency of a GPU-pinned run. The GPU hint switches to a neutral "by-design" note in this mode.
- API: `POST /api/mode {"id": "llama", "mode": "dual" | "single"}`; persisted as `engines[].mode`.

## Why Task Manager / the engine itself get "Access denied" (root cause)

With >64 logical cores Windows enables **processor groups**: group0 = NUMA0 = CPU0 socket (36 cores), group1 = NUMA1 = CPU1 socket. The walls that actually exist:

| Channel | Mechanism | Why it fails |
|---|---|---|
| Task Manager "Set affinity" | `SetProcessAffinityMask` (64-bit, single-group semantics) | Once threads span two groups it must return Access denied → the "can't set it after the model loaded" symptom |
| llama.cpp `--cpu-mask` | `SetThreadAffinityMask` (also 64-bit single-group) | The source admits it: `ggml_thread_apply_affinity` — "TODO: support > 64 CPUs"; the Windows NUMA pinning is an empty stub |

*Correction (2026-12-17):* an earlier version of this table claimed external `SetThreadGroupAffinity` was refused for non-confined processes even with SeDebugPrivilege. Re-measured: with adequate rights the call succeeds **across groups** on live processes — that is precisely what enables All-cores mode. The historical symptom came from the *legacy* APIs above (and elevation mismatch), not from the group APIs.

## The break (verified working)

**Primary channel: `SetProcessGroupAffinity` (kernelbase.dll)** — relocates a live process across groups; the kernel carries every thread to the target socket. Once confined:
- new threads inherit the group automatically (the engine cannot escape by spawning more);
- the per-thread group APIs unlock — strongest form.

**Secondary channel: `SetThreadGroupAffinity` re-pin every second** — sweeps any escaped or drifted thread.

Process mode badge: `·P` = process confined (strongest); `·T` = process refused confinement (only happens to processes started before this tool whose threads already span both groups — a Win32 kernel limit). It then falls back to per-thread re-pinning every second, **with equivalent placement**. `·D` = all-cores placement across both groups.

## On "hijacking" (conclusions)

- **Startup-stage hijack: the watcher already is one.** A new engine process is caught ≤1 s after creation, before its threads scatter — the group move succeeds on the first try → **born into the pinned state**, swap freely afterwards. This is why llama-server landed 77/77 threads in one shot.
- ~~An IFEO launch shim (`Image File Execution Options\\<exe>\\Debugger`) that creates the process with a multi-group attribute~~ — **moot, measured**: Windows has no "multi-group creation" attribute (the documented one picks the main thread's birth group only), and cross-group thread moves work on live processes anyway. All-cores mode is implemented natively without touching the registry.
- **Runtime DLL injection / remote-thread hijacking: not recommended.** Thread-group APIs + process-group relocation already cover every need; injection only adds instability and security risk.

## Configuration (config.json)

| Field | Description |
|---|---|
| `interval_ms` | Re-pin period (default 1000; UI allows 250–10000) |
| `locked` | Master switch for everything pinning (false = nothing is pinned, manual Apply included; UI checkbox or `--pause`/`--resume`) |
| `startup_grace_ms` | Delay before the first pin of a freshly seen process (default 0; set 2000–10000 if an engine dislikes affinity changes during startup) |
| `apply_existing` | Also take over processes that existed before the app started (default false, avoids surprises) |
| `gpu_invert` | Flip the inferred GPU↔socket mapping (default false). Use when a restart-after-move benchmark contradicts the green/amber hints — measurement beats inference |
| `lang` | UI language `auto`/`zh`/`en`/`ru` |
| `engines[].exe` | Process names to watch (currently `strata.exe`, `llama-server.exe`) |
| `engines[].cpu` | Assigned physical socket (0/1); UI changes are written back instantly |
| `engines[].mode` | `single` (default) = pin to `cpu`; `dual` = all-cores, threads round-robin across both sockets; `flat` = **Flat mode**: pinned to `cpu` side, but every thread owns one physical core (primary first, then HT siblings) — kills SMT contention for few-thread heavy pools (e.g. CPU expert pools); `flatdual` = **Dual-socket flat**: one worker per physical core across *both* CPUs (36 cores, primaries alternating sockets) — both nodes' memory bandwidth + zero SMT contention; payoff depends on whether model pages actually live on both nodes (A/B it yourself). Sibling pairs are auto-calibrated on first enable (~1 s native spin probe with positive+negative controls, cached in `flat_map`); if calibration can't prove itself against load noise it degrades to plain pinning/dual and retries. |

Process names match this machine's setup: Strata = `strata.exe` (AppData\Local\Strata\components\engine\...\strata.exe); Llama = `llama-server.exe` (`.unsloth\llama.cpp\build\bin\Release\llama-server.exe`, launched by Unsloth Studio). Do **not** add `python.exe` to the watch list — both stacks use Python and the names would clash.

## Files

| File | Purpose |
|---|---|
| `SlotLock.exe` (from Releases) | Single-file build: no Python, double-click to run |
| `启动控制器.bat` | Source-mode launcher with self-elevation (find Python → serve → open browser) |
| `server.py` | The entire backend (pure stdlib + ctypes, zero pip dependencies) |
| `web/` | Frontend (HTML/CSS + vendored GSAP 3.12.7 + `i18n.js` zh/en/ru dictionaries — works offline) |
| `probe_topology.py` | Read-only probe: topology + per-thread placement of any pid |
| `diag_affinity.py` / `diag_processmove.py` | Permission / process-group diagnostics (for debugging "Access denied") |
| `restart-helper.bat` | Internal restart helper |
| `logs\slotlock.log` | Runtime log of the exe build (auto-created, truncated past 2 MB) |

The actual console (dual 72-core box, engines locked to CPU1 / CPU0):

<img width="1718" height="982" alt="局部截取_20261212_093654" src="https://github.com/user-attachments/assets/9ab5d67b-64df-400b-af37-3db8191f2562" />

## Building the exe

Any internet-connected Windows with Python 3.8+:

```bat
pip install pyinstaller
pyinstaller --noconfirm --clean --onefile --noconsole --uac-admin ^
  --name SlotLock --add-data "web;web" server.py
```

Output: `dist\SlotLock.exe` (~8 MB). Notes:

- `--uac-admin` bakes `requireAdministrator` into the manifest → double-click always passes UAC, equivalent to the launcher script's self-elevation;
- `--add-data "web;web"` embeds the frontend into the single file (extracted to a temp dir at runtime), while `config.json` and logs always live **next to the exe** (portable, hand-editable);
- no console window, hence the log file at `logs\slotlock.log`;
- the build is unsigned, so SmartScreen may show "unknown publisher" on first download — expected (local double-click is unaffected).

## Limits & notes

- Administrator + SeDebugPrivilege are required (handled automatically by the launcher/exe manifest); otherwise high-integrity processes all return "Access denied".
- `llama.cpp` / Strata were **never modified** — all analysis was read-only. This tool only calls kernel affinity APIs: no injection, no suspension, no memory writes.
- Topology-aware: on machines where NUMA ≠ processor group 1:1, the startup banner warns.
- Debug API: `POST /api/shutdown` stops the server (bound to 127.0.0.1 only).
