# Readable decompiled firmware source (private companion repo)

The full readable decompilation of the WH-1000XM4 v2.5.0 firmware is **not**
stored in this repository. It lives in a separate private repository:

**https://github.com/randwardatake/xm4-firmware-readable** (commit `5517d84`)

## What it contains

* 7,158 decompiled functions in 185 `.c` files under `src/arm_cm4/` (12
  subsystems), `src/xtensa_dsp1/` and `src/xtensa_dsp_tables/`, grouped by
  subsystem and split at 40 functions per file.
* 22 evidence-based renames (decompiled body + string references +, in key
  cases, device verification), 1,014 string-derived names (hypotheses), the
  rest keep Ghidra `FUN_*` auto-names. Renames are applied at call sites too.
* `include/` with pseudo-type and symbol-map headers; `docs/` with the full
  function index, string-reference index, change surface and dump audit.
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
