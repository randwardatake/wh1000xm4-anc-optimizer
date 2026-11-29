# wh1000xm4-anc-optimizer

[![CI](https://github.com/randwardatake/wh1000xm4-anc-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/randwardatake/wh1000xm4-anc-optimizer/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-v0.1.0-blue.svg)](pyproject.toml)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776AB.svg?logo=python&logoColor=white)](pyproject.toml)
[![Email](https://img.shields.io/badge/email-randward%40proton.me-6d4aff.svg?logo=protonmail&logoColor=white)](mailto:randward@proton.me)

Open tools for the **Sony WH-1000XM4** over Bluetooth on Linux: back up and inspect the headset's NVDM settings store, flash official Sony firmware (including downgrades), switch ANC modes, read and write device RAM over RACE, apply EQ presets, and an experimental spatial-audio prototype. Includes firmware reverse-engineering notes for the Airoha AB1562 platform. The goal is to grow this into a toolkit for other Sony headphones built on the same chipset.

> **Unofficial project.** Not affiliated with, endorsed by or supported by Sony. Use at your own risk: writing to a headset can damage it and may void your warranty.

Every claim in this repository is graded by evidence in **[docs/STATUS.md](docs/STATUS.md)** (device-verified, user-reported, simulation only, unverified, contradicted). Read it before you write anything to a device.

## What works today

| Feature | Command | Status |
|---|---|---|
| Back up the 512 KiB NVDM store over Bluetooth | `python3 tools/backup_nvdm.py` | Device-verified |
| Parse a dump (all items, checksums, name hashes) | `python3 -m xm4_optimizer parse <dump.bin>` | Device-verified on a real dump |
| Flash official Sony firmware, e.g. downgrade 3.0.1 → 2.5.0 | `python3 tools/flash_firmware.py --mac <MAC> --firmware <file.bin>` | Device-verified in both directions between 2.5.0 and 3.0.1 ([test record](docs/research/ANC_FIRMWARE_COMPARISON.md)) |
| Read firmware version, battery and ANC mode | `python3 -m xm4_optimizer status` | Device-verified |
| Switch noise cancelling / ambient / wind / off | `python3 -m xm4_optimizer anc nc\|ambient [--level 1-20] [--voice]\|wind\|off\|status` | Device-verified, with readback |
| Read/write device RAM via RACE | `tools/verify_coefset.py`, `tools/post_cycle_verify.py` | Device-verified; READ_ADDRESS (`0x1680`) and WRITE_ADDRESS (`0x1681`) work without authentication |
| RACE protocol dispatch table and firmware analysis | — | Firmware-verified; full command table mapped, NVDM handler structure identified ([details](docs/STATUS.md#hardware-access)) |
| EQ presets for EasyEffects and Equalizer APO | [`presets/`](presets) | Ready to use |
| ANC filter synthesis and dry-run | `python3 -m xm4_optimizer --mock --dry-run` | Simulation only |
| `inject` / `verify` / `rollback` of ANC filters (legacy tool) | — | **Disabled on hardware.** Their storage model is contradicted by a real dump ([details](docs/STATUS.md#anc-calibration-inject-verify-rollback)). They run with `--mock` only. |
| Persistent ANC coefficient injection | `python3 tools/anc_coeff_inject.py --mac <MAC> --gain 7.5` | **Device-verified on v2.5.0 (2026-11-20):** NCOPTSET bias + a real NC Optimizer run writes a non-identity `config/optimizer_coeff` that survives a power cycle. Verify the stored words and check for howling; the DSP transforms the bias. ([details](docs/STATUS.md#anc-calibration-inject-verify-rollback)) |
| Desktop control app (Headset, Settings, Firmware, Backup & NVDM, ANC coefficients, Changeable values, Spatial) | `python3 -m xm4_optimizer.gui` or `xm4-optimizer-gui` | Runs on Linux (launched and checked here); Windows and macOS backends are included but not device-tested here. The **Changeable values** tab reads/writes all 79 whitelisted NVDM items and MDR system parameters, with plain-language help for non-programmers. |
| Spatial audio (AeroSpatial: PipeWire + Steam Audio) | see [aerospatial/pipewire/README.md](aerospatial/pipewire/README.md) | Experimental; failed its first listening test |
| Custom voice prompt packs | — | One Disco Elysium pack was installed and heard on the test unit; the installer script is not in the repo, CLI support is planned ([details](docs/STATUS.md#voice-prompts)) |
| ANC off at startup | — | **Not possible** on retail firmware: ANC is forced on at boot in firmware, and `test_nc_disable` is reverted by the power-off cache flush. See [STATUS.md](docs/STATUS.md#verified-findings-2026-11-30-write-paths-boot-anc-logs). |
| Read/write all firmware settings from the GUI | `python3 -m xm4_optimizer.gui` → "Changeable values" tab | Device-verified: 79 MDR `0xFF/6` whitelist items and the MDR system parameters can be read and written without a firmware patch ([details](docs/STATUS.md#verified-findings-2026-11-30-write-paths-boot-anc-logs)) |

## Requirements

- Linux with BlueZ (`bluetoothctl`), Python 3.10+, `numpy`.
- For the desktop app, `tkinter` (a system package on many Linux distributions).
- The headset paired and connected.
- At least 50% battery, the headset within about 1 m of the adapter, and audio playback paused before long transfers. Do not power off the headset during a write.

```sh
git clone https://github.com/randwardatake/wh1000xm4-anc-optimizer.git
cd wh1000xm4-anc-optimizer
pip install numpy

bluetoothctl devices | grep -i "WH-1000XM4"   # note the MAC address
```

## 1. Back up first

```sh
python3 tools/backup_nvdm.py --mac <MAC> --out my_xm4_nvdm.bin
python3 -m xm4_optimizer parse my_xm4_nvdm.bin
```

The backup writes a `.sha256` file next to the dump. Keep both.

**Do not post your dump publicly.** It contains your headset's Bluetooth address and serial number, and the pairing records of your phones and computers (`BT/paired_*`). See [privacy](docs/STATUS.md#privacy-what-an-nvdm-dump-contains).

## 2. Flash official firmware (upgrade or downgrade)

The flasher sends an official, Sony-signed firmware image over RFCOMM using the Airoha FOTA sequence. The headset checks the image (`0x1C01`) before it commits and reboots. This project does not host Sony firmware.

**Where to get v2.5.0.** The image used on the test device comes from the community archive [lzghzr/MDR_Proxy](https://github.com/lzghzr/MDR_Proxy), which mirrors files from Sony's update server (`info.update.sony.net`):

```text
firmware/2943/MDRID294300/UPG_2.5.0_20210413_enc.97529f0f6630238e77ce76bfc6766aa5616e78e7.bin
SHA-1   97529f0f6630238e77ce76bfc6766aa5616e78e7
SHA-256 ee2a4b60c5f322d56fd9e6ea51778cbbc847f816781c385f40d45959555ac508
```

The flasher checks the file's SHA-256 against the five known official WH-1000XM4 images (2.5.0, 2.6.0, 2.7.1, 2.9.0, 3.0.1, listed in `xm4_optimizer/firmware.py`) and refuses anything else. You can also check it yourself:

```sh
sha256sum UPG_2.5.0_20210413_enc.*.bin
python3 tools/flash_firmware.py --mac <MAC> --firmware UPG_2.5.0_20210413_enc.97529f0f6630238e77ce76bfc6766aa5616e78e7.bin
```

`MDRID294300` is the WH-1000XM4. Do not flash it onto any other model. The owner reported stronger ANC and no hiss after downgrading to 2.5.0; that is a listening report, not a measurement.

## 3. EQ presets

| File | Use |
|---|---|
| `presets/Sony WH-1000XM4 (ANC on) ParametricEq_EASYEFFECTS.txt` | AutoEq parametric EQ for the WH-1000XM4 with ANC on, EasyEffects import format |
| `presets/Sony WH-1000XM4 (ANC on) ParametricEq_EQAPO.txt` | The same EQ for Equalizer APO (Windows) |
| `presets/Sony_WF-1000XM4_SuperReview_3D_Spatial.json` | EasyEffects preset (EQ + crossfeed + stereo tools) built on the **WF**-1000XM4 Super Review target, which the owner preferred by ear on the WH-1000XM4 |
| `presets/Sony_WF-1000XM4_ANC_on_SuperReview_EQ.txt` | The WF-target EQ for Equalizer APO |

EasyEffects (Flatpak):

```sh
cp presets/Sony_WF-1000XM4_SuperReview_3D_Spatial.json ~/.var/app/com.github.wwmm.easyeffects/data/easyeffects/output/
flatpak run --command=easyeffects com.github.wwmm.easyeffects -l Sony_WF-1000XM4_SuperReview_3D_Spatial
```

## 3b. Runtime settings over MDR (no firmware or NVDM writes)

The official app changes most user settings through the Sony MDR v1 control service, not through raw flash writes. The same commands are exposed here; the firmware persists the resulting state itself. Command bytes were device-verified on firmware 2.5.0 by [Fanxingkeming/sony-headphones-control](https://github.com/Fanxingkeming/sony-headphones-control/blob/main/docs/protocol-reference.md) (see [STATUS.md](docs/STATUS.md)).

```sh
python3 -m xm4_optimizer settings get all
python3 -m xm4_optimizer settings set speak-to-chat 0
python3 -m xm4_optimizer settings set voice-guidance off
python3 -m xm4_optimizer settings set auto-power-off 0x1100   # disable auto power off
python3 -m xm4_optimizer settings set dsee 0
python3 -m xm4_optimizer settings set eq-preset 0             # EQ off
python3 -m xm4_optimizer settings set eq-bands 0,0,0,2,6,10   # six gains in dB, -10..10
```

Supported keys: `touch-panel`, `multipoint`, `dsee`, `connection-quality`, `pause-when-removed`, `auto-power-off`, `speak-to-chat`, `voice-guidance`, `eq-preset`, `eq-bands`. Voice guidance uses MDR Table 2; the language **pack** itself is a large CDN download handled by Sony's app and is not implemented here. For the 79 raw NVDM keys (including `assignable_btn`, `assignable_btn_remote`, `eq_custom1/2`, `stc_*`, `boot_option`) use the desktop app's **Changeable values** tab or `tools/mdr_nvdm_write.py` — these go through the MDR `0xFF/6` whitelist and persist across reboot.

## 3c. Persistent ANC coefficient injection (device-verified on v2.5.0)

Back up the NVDM first. The tool sends the synthesized filter as 10 `AT+NCOPTTOOL=NCOPTSET` bias words, starts the NC Optimizer over MDR (`84 01 00 01`), then dumps the NVDM and checks `config/optimizer_coeff`:

```sh
python3 tools/anc_coeff_inject.py --mac <MAC> --gain 7.5 --out anc_inject
```

The firmware transforms the supplied bias, so the stored words are **not** the injected ones. Power-cycle the headset and re-dump before using the change with audio, then check stability and listen for howling at low volume. Direct RACE/ATCI NVDM writes do **not** work; the optimizer's generation-end handler is what makes the value persistent ([evidence](docs/STATUS.md#anc-calibration-inject-verify-rollback)).

## 4. Spatial audio (experimental)

AeroSpatial places the left and right channels on two virtual speakers using an HRTF (Valve Steam Audio). It is stereo virtualization: it cannot recover instrument positions or height from a stereo recording, and it does not decode Sony 360 Reality Audio or Dolby Atmos. The first live Spotify test sounded muffled and collapsed to the center. Fixes are in place but have not passed a new listening test. See the [Linux notes](aerospatial/pipewire/README.md), the [roadmap](docs/SPATIAL_ROADMAP.md) and the [literature review](docs/research/SPATIAL_AUDIO_LITERATURE.md).

## Documentation

| Document | Content |
|---|---|
| [docs/STATUS.md](docs/STATUS.md) | Evidence ledger for every claim |
| [docs/HARDWARE_AND_NVDM.md](docs/HARDWARE_AND_NVDM.md) | NVDM format verified against a real dump |
| [docs/WIRE_PROTOCOLS.md](docs/WIRE_PROTOCOLS.md) | Sony MDR (RFCOMM 11) and Airoha RACE (RFCOMM 21) framing |
| [docs/DSP_ACOUSTIC_THEORY.md](docs/DSP_ACOUSTIC_THEORY.md) | Filter math behind the simulator |
| [docs/SPATIAL_ROADMAP.md](docs/SPATIAL_ROADMAP.md) | Spatial audio plan and acceptance gates |
| [docs/research/](docs/research) | Linux, Windows, Android, Sony 360RA and literature notes |

## Project layout

```text
xm4_optimizer/   Python package and CLI (python3 -m xm4_optimizer); gui.py is the Tkinter desktop app
  transport/     MDR and RACE framing, RFCOMM sockets, in-memory device emulator, Windows/macOS backends
  nvdm/          NVDM parser (validated on a real dump); cxd90050.py holds the unverified biquad model
  dsp/           Q4.28 fixed point, biquad synthesis, stability checks, frequency response
  safety/        dry-run, injector, verifier, rollback (emulator only, see STATUS)
tools/           backup_nvdm.py, flash_firmware.py, anc_coeff_inject.py (device-proven), optimizer_trigger.py, mdr_nvdm_write.py, config_write_probe.py / nvkey_write_probe.py (write-path experiments), Steam Audio download and PipeWire scripts
aerospatial/     C++ spatial audio prototype (Steam Audio + PipeWire)
presets/         EQ presets
tests/           506 Python tests (501 passed, 5 skipped; emulator, parser fuzzing, DSP); C++ tests live in aerospatial/tests
docs/            Documentation
```

## Tests

```sh
pip install pytest numpy
python3 -m pytest
```

The tests run against an in-memory emulator. Passing tests do not show that a write path works on a real headset.

## Roadmap

1. **Repository hygiene (done 2026-10-26):** English documentation, evidence ledger, write commands disabled on hardware, licence fixed.
2. **Firmware reverse engineering (done 2026-11-20, extended 2026-11-29):** v2.5.0 fully decompiled (7,158 functions across ARM CM4 + two Xtensa DSP sections), RACE dispatch table mapped, both NVDM write paths for `config/optimizer_coeff` identified (generation end `FUN_082bb5d8`, power-off batch `FUN_082bb4b8`). A structured, evidence-annotated readable source tree is in a private companion repository (see docs/research/DECOMPILED_SOURCE.md). A persistent custom coefficient was achieved via NCOPTSET bias + optimizer start; the DSP still transforms the bias, so exact coefficient control is open.
3. **Device-proven tools into the package:** move the tested backup and flash code paths into the library, check firmware files against known hashes, and add **voice-pack** commands (extract, build, install) using the same upload sequence as Sony's app ([fix-whxm4-voice](https://github.com/aaron-p1/fix-whxm4-voice) documents it).
4. **More Sony models:** per-model profiles, a dump → partition extraction → **redaction** workflow so owners can share data safely, and a contributor guide for forks.
5. **Apps:** Tkinter desktop app on a shared core (Linux launched here; Windows/macOS backends included but not device-tested). An Android front end is still to do; on Android, features that need root would be listed in the normal app and marked "root only".

## Acknowledgments

The desktop app is built on the "XM4 Control" GUI contributed by **abdulhajiyev**
(Windows support + GUI base, [PR #4](https://github.com/randwardatake/wh1000xm4-anc-optimizer/pull/4)); the macOS IOBluetooth bridge came from
**lonelyversemaker** ([PR #3](https://github.com/randwardatake/wh1000xm4-anc-optimizer/pull/3)). Some of the unified GUI and its tests were AI-assisted. See [CREDITS.md](CREDITS.md).

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). Third-party components keep their own licences: Valve Steam Audio (Apache-2.0) is downloaded separately by `tools/download_steamaudio.py` and is not part of this repository.
