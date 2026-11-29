# Readable decompiled firmware source (private companion repo)

The full readable decompilation of the WH-1000XM4 v2.5.0 firmware is **not**
stored in this repository. It lives in a separate private repository:

**https://github.com/randwardatake/xm4-firmware-readable** (commit `1b31a4d`, branch `master`)

## What it contains

* 7,158 decompiled functions across three CPU sections (5,406 ARM CM4,
  1,515 Xtensa DSP1, 237 Xtensa DSP2), arranged as a source-like tree of
  **1,403 `.c` files in 118 module folders** recovered from the firmware's
  original build paths (`/home/slave/jenkins/workspace/ballet/.../mcu/...`),
  e.g. `src/arm_cm4/driver/mt2811/hal_uart/`.
* 22 evidence-based renames (decompiled body + string references +, in key
  cases, device verification), 1,172 named functions total, ~39,343 resolved
  string literals, the rest keep Ghidra `FUN_*` auto-names. Each function file
  records `ORIGINAL_PATH`, `CALLS`, `CALLERS`, `WHERE USED` and resolved
  literals so a reader can see what calls it and where.
* `include/ghidra_compat.h` defines the pseudo-types; `docs/` holds
  `QUICK_START.md`, `CALL_GRAPH.md`, `MODULES.md`, the full function index,
  string-reference index, change surface and dump audit. Every file carries a
  PSEUDO-SOURCE warning.
* Provenance: combined dump SHA-256
  `0822de75d6a6834a8c516ca0f4bf6e5627495f4f912625e6b4138eb643ed7638`,
  matching the official decompressed v2.5.0 image. See `CREDITS.md` there.

It is Ghidra pseudo-code, not compilable original Sony source. Contact the
maintainer for access if you need it.

## Why separate

The main repository stays small and avoids distributing third-party firmware
derivatives under its GPL-3.0 license. The private companion repo keeps the
analysis reproducible without putting 13 MB of decompiled code into this
project's history. See also [ANC_FIRMWARE_COMPARISON.md](ANC_FIRMWARE_COMPARISON.md).
