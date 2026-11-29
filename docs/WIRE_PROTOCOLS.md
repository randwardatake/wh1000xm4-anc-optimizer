# Bluetooth RFCOMM Wire Protocols: Sony MDR (Ch 11) & Airoha RACE (Ch 21)

This document specifies the binary wire framing, byte-stuffing rules, opcodes, and checksums used by `xm4_optimizer` to communicate with the **Sony WH-1000XM4** over Bluetooth Classic RFCOMM.

> **Evidence.** Channels 11 (MDR) and 21 (RACE), RACE page read `0x0403` and the FOTA sequence are **device-verified** by the backup and firmware-flash tools (see [STATUS.md](STATUS.md)). Section 3.4 (ATCI coefficient commands) is **unverified**. **Correction (live test 2026-10-26):** channel 11 is not the control channel. It answers no GET requests; the Sony control service is UUID `96cc203e-5068-46ad-b32d-e316f5e069ba`, which uses the same `0x3E … 0x3C` framing with message type `0x0C` and answered firmware version, battery and ambient-sound requests. On the tested unit it is RFCOMM channel 9 (the channel earlier versions of this document called "Serial HPC" and believed silent, because it was probed with wrong frames). `xm4_optimizer/transport/sdp.py` resolves the channel by SDP; do not hard-code it. Commands and payloads: `xm4_optimizer/transport/sony_control.py`. Independent public references for these protocols: [Plutoberth/SonyHeadphonesClient](https://github.com/Plutoberth/SonyHeadphonesClient) (MDR) and [auracast-research/race-toolkit](https://github.com/auracast-research/race-toolkit) (RACE).

---

## 1. RFCOMM Service Discovery Map (Firmware v3.0.1)

An SDP browse (`sdptool browse <MAC>`) on a retail WH-1000XM4 (`v3.0.1`) exposes two vendor RFCOMM services of interest:

| RFCOMM Channel | Service Name | Service UUID | Protocol | Notes |
|---|---|---|---|---|
| **Channel 11** | `Serial MC` | `b9b213ce-eeab-49e4-8fd9-aa478ed1b26b` | **Sony MDR v1/v2** | Sony MDR v1/v2 framing and update-mode handshake only; it acknowledges frames but answers no GET requests. Not the everyday control channel (see correction above). |
| **Channel 21** | `Airoha_APP` | `8901dfa8-5c7e-4d8f-9f0c-c2b70683f5f0` | **Airoha RACE / ATCI** | Direct binary flash access (`0x0402`/`0x0403`/`0x0404`) and Hayes ATCI command tunnel (`0x0F92`). |

---

## 2. Sony MDR v1/v2 Framed Protocol (RFCOMM Channel 11)

Implemented in [`xm4_optimizer/transport/protocol_mdr.py`](../xm4_optimizer/transport/protocol_mdr.py).

### 2.1 Unescaped Inner Structure

Before byte-stuffing, an MDR frame consists of:

```
+---------------+-------------+------------------+-------------------+---------------+
| Data Type (1B)| Seq Num (1B)| Payload Len (4B) | Payload (N bytes) | Checksum (1B) |
+---------------+-------------+------------------+-------------------+---------------+
|   uint8_t     |   uint8_t   |  uint32_t BE     |   uint8_t[N]      | sum(0..N+5)   |
+---------------+-------------+------------------+-------------------+---------------+
```

- **Checksum:** 8-bit unsigned sum modulo 256 (`sum(inner_bytes[:-1]) & 0xFF`).
- **Common Data Types:**
  - `0x00`: `DATA_MDR` (Standard MDR command/response)
  - `0x01`: `ACK` (`3e 01 <seq> 00 00 00 00 <chk> 3c`)
  - `0x0C`: `DATA_MDR_NO2` (Extended v2 capability / DNC / EQ tables)
  - `0x2E`: `SHOT_MDR_NO2`

### 2.2 Framing Delimiters & Byte Stuffing (`0x3D` Escape)

Every inner frame is byte-stuffed and wrapped between `START_MARKER = 0x3E` (`'>'`) and `END_MARKER = 0x3C` (`'<'`):

| Raw Byte | Escaped Two-Byte Sequence | Rule |
|---|---|---|
| `0x3C` (`END_MARKER`) | `0x3D 0x2C` | `[0x3D, (b - 0x10) & 0xFF]` |
| `0x3D` (`ESCAPE_BYTE`) | `0x3D 0x2D` | `[0x3D, (b - 0x10) & 0xFF]` |
| `0x3E` (`START_MARKER`) | `0x3D 0x2E` | `[0x3D, (b - 0x10) & 0xFF]` |

### 2.3 Firmware v3.0.1 Channel 11 Initial Handshake Quirk

Immediately upon `connect((bd_addr, 11))`, firmware v3.0.1 transmits an unsolicited 26-byte framed packet (`seq = 0`). The host **must** reply with an ACK for `seq = 0`:

```
3e 01 00 00 00 00 00 01 3c
```

Only after this initial ACK does the headset respond to `CONNECT_GET_PROTOCOL_INFO` (`0x00 0x00`) or `UPDT_SET_STATUS` (`0x06 0x01 0x00`, which enables update mode for `Airoha_APP` on Channel 21).

---

## 3. Airoha RACE Binary Protocol (RFCOMM Channel 21)

Implemented in [`xm4_optimizer/transport/protocol_race.py`](../xm4_optimizer/transport/protocol_race.py).

### 3.1 RACE Header (`6` bytes, `<BBHH`)

```
struct race_header_t {         // <BBHH (6 bytes, little-endian)
    uint8_t  head;             // 0x05 (Standard) or 0x15 (FOTA Extended)
    uint8_t  type;             // 0x5A = Command (Expects Response), 0x5B = Response, 0x5C = Cmd (No Resp), 0x5D = Indication
    uint16_t length;           // sizeof(cmd_id) + sizeof(payload) = 2 + N
    uint16_t cmd_id;           // RACE Opcode
};
```

### 3.2 Flash & ATCI Opcodes

| Opcode (`cmd_id`) | Name | Request Payload | Response Payload |
|---|---|---|---|
| `0x0403` | `FLASH_PAGE_READ` | `<BBI` (`storage_type=0x00`, `page_shift=0x01`, `uint32_t address`) | `<BI` (`return_code`, `uint32_t address`) + `uint8_t data[256]`. Note: the device-tested backup tool takes page data at byte 14 of the full frame (6-byte header + 8 bytes), i.e. 3 bytes later than this layout implies; reconcile before relying on it. |
| `0x0402` | `FLASH_PAGE_PROGRAM` | `<BBBI` (`storage_type`, `num_pages=0x01`, `uint8_t fota_crc8`, `uint32_t address`) + `uint8_t data[256]`. For FOTA, `storage_type` and the absolute `address` come from the `0x1C00` reply (device-verified 2026-10-26: storage `0x01`, partition at `0x00510000`). The FOTA-session header uses `head=0x15`. | `<BI` (`return_code`, `uint32_t address`) |
| `0x0404` | `FLASH_PARTITION_ERASE` | `<BII` (`storage_type`, `uint32_t length=0x1000`, `uint32_t address`), one command per 4 KB block at an absolute address inside the `0x1C00` partition. Erasing at address 0 on storage 0 is refused with status `0x02` (device-verified 2026-10-26). | `<BI` (`return_code`, `uint32_t address`) |
| `0x1C00` | `FOTA_PARTITION_INFO` | `00` | `status`, `uint8_t partition_id`, `uint8_t storage_type`, `uint32_t address`, `uint32_t length` (little-endian). Device-verified 2026-10-26: `00 00 01 00 00 51 00 00 f0 5f 00`. |
| `0x0F92` | `ATCI_TUNNEL` | ASCII AT command string terminated with `\r\n` | ASCII AT response (`+HWPTOOL: ...\r\n\r\nOK\r\n`) |

### 3.3 Airoha FOTA Page Checksum (`fota_crc8`)

> **Correction 2026-11-30:** the algorithm below (CRC-8 Maxim/Dallas with final bit-reversal) is what `tools/flash_firmware.py:page_crc()` uses and is what shipped the official image, but cross-checking against the open-source `librace` implementation (`auracast-research/race-toolkit`) shows the firmware `fota_checksum` is a **different table-driven variant**: `cs=0; for b: cs=TBL1[cs^b]; return (TBL2[cs>>4] | (TBL2[cs&0xF]<<4)) & 0xFF` with a 256-byte table (`poly 0x31`) and `TBL2=[0,8,4,12,2,10,6,14,1,9,5,13,3,11,7,15]`. For the patched page both variants happen to give `0x3f`. The official flasher is proven; the discrepancy matters only when crafting custom page writes.

Each 256-byte page written via `0x0402` (`FLASH_PAGE_PROGRAM`) includes a 1-byte `fota_crc8`. `tools/flash_firmware.py` computes it with **CRC-8 Maxim/Dallas** (polynomial `0x31`, $x^8 + x^5 + x^4 + 1$, initial value `0x00`) with the final 8-bit register **bit-reversed**:

```python
def compute_fota_checksum(data: bytes) -> int:
    crc = 0x00
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x31) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    # Bit-reverse the 8-bit CRC result
    rev = 0
    for i in range(8):
        if crc & (1 << i):
            rev |= 1 << (7 - i)
    return rev
```

### 3.3b RAM Read/Write Opcodes

| Opcode (`cmd_id`) | Name | Request Payload | Response Payload | Level |
|---|---|---|---|---|
| `0x1680` | `READ_ADDRESS` | `\x00\x00` + `<I` (LE address) | 6-byte header + `ret(1)` + `unk(2)` + `addr(4)` + `data(4)` | **Device-verified** |
| `0x1681` | `WRITE_ADDRESS` | `\x00\x00` + `<I` (LE address) + `data(4)` | 6-byte header + `ret(1)` + ... | Exists, **unverified** |

**READ_ADDRESS (0x1680)** — Device-verified on firmware 2.5.0, 2026-10-26. Reads 4 bytes from any address in the MT2811 memory map. Confirmed reads from SRAM (0x04000000–0x0400000C) and code regions (0x08000000+, 0x10000000+). The vector table at 0x00000000 reveals:

| Vector | Address | Note |
|---|---|---|
| SP (initial) | `0x04004000` | Top of ~16 KB SRAM |
| Reset | `0x081B9001` | Thumb bit set; entry at 0x081B9000 |
| NMI | `0x100001C9` | Second code region |
| HardFault | `0x100001D7` | Second code region |

**WRITE_ADDRESS (0x1681)** — Returns `ret=0` (accepted) but a write to `0x04080F00` did not change the readback value. This address is likely outside the actual SRAM (SP=0x04004000 implies ~16 KB from 0x04000000). A proper test within the confirmed SRAM range (0x04000000–0x04004000) has not been done yet. If writes work, the inject strategy is: write custom `optimizer_coeff` to the RAM buffer → firmware saves RAM→NVDM at power off → persistent.

### 3.3c ATCI Tunnel Status

**ATCI (0x0F92)** — **Dead on retail firmware 2.5.0.** Live test 2026-10-26: sending `AT\r\n` and `ATI\r\n` over RACE opcode `0x0F92` produced no response (timeout). The ATCI tunnel may be disabled in retail firmware. The `AT+HWPTOOL=COEFSET` path documented below is therefore not viable on v2.5.0.

**ATCI relay (`0x020C` / `0x020D` + `0x0A00`)** — the relay **is** live on v2.5.0 (2026-11-30): `0x020C` enables it (`05 5b 04 00 0c 02 00 01`), `0x020D` disables it. AT commands sent as `0x0A00` tunnel payloads return only a 9-byte **status** packet, not the AT text: `AT`→`00`, `AT+SYSLOG?`→`47` ('G'), `AT+XATASYNCLOG?`→`59` ('Y'), `AT+EPORT=0`→`3d` ('='). No unsolicited log text appears on RFCOMM ch21. `atci_send_data` (`FUN_082057f0` → `FUN_08205354`) routes text through `FUN_08245c40` (the FOTA tunnel) when `DAT_082053fc==1`; that path is separate from the RACE response and was not captured. USB syslog uses `FUN_081cfecc` (USB callback 100) → `FUN_081d0050` → ring buffer, but live USB capture is blocked because the Sony HID node re-enumerates away after a Bluetooth reconnect.

### 3.4 ATCI DSP Coefficient Commands (`0x0F92`)

> **Unverified.** The strings `AT+HWPTOOL=COEFSET` and `AT+ENVDM` exist in the firmware v3.0.1 image, but the argument format below was never confirmed and it is unknown whether retail firmware accepts ATCI over RACE. Do not rely on these commands.

Live CXD90050 coefficient registers can be staged and queried through the RACE ATCI tunnel:
- **Stage Single Biquad Section:**
  ```
  AT+HWPTOOL=COEFSET,<filter_id>,<stage_idx>,0x<a1>,0x<a2>,0x<b0>,0x<b1>,0x<b2>
  ```
- **Read Back Single Biquad Section:**
  ```
  AT+HWPTOOL=COEFGET,<filter_id>,<stage_idx>
  -> +HWPTOOL: COEFGET,<filter_id>,<stage_idx>,0x<a1>,0x<a2>,0x<b0>,0x<b1>,0x<b2>\r\n\r\nOK\r\n
  ```
- **Commit Staged RAM Parameters to NVDM:**
  ```
  AT+ENVDM=W
  -> +ENVDM: W,OK\r\n\r\nOK\r\n
  ```
