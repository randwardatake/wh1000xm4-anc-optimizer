"""Headless-safe helpers for the Tkinter desktop app.

Everything in this module can be imported and tested without a display: it holds
the small glue functions that turn CLI/library return values into text for the
log panel, plus payload builders for the NVDM item panel. All protocol work is
delegated to the existing public APIs in :mod:`xm4_optimizer.cli`,
:mod:`xm4_optimizer.nvdm` and ``tools/``; nothing here reimplements a wire
format.

The GUI base and the payload-preview idea come from abdulhajiyev (PR #4);
see CREDITS.md.
"""

from __future__ import annotations

import contextlib
import io
from pathlib import Path
import sys
from typing import Callable, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from xm4_optimizer import cli
from xm4_optimizer.dsp.synthesizer import synthesize_optimizer_coeff
from xm4_optimizer.nvdm.cxd90050 import OPTIMIZER_COEFF_SIZE, OptimizerCoefficient
from xm4_optimizer.nvdm.parser import parse_nvdm_image
from xm4_optimizer.transport.sony_control import AmbientSoundState, AncMode

# 79 NVDM items the firmware accepts via MDR tandem-test 0xFF/6. Extracted from
# the v2.5.0 whitelist at 0x0831CCBC (name pointers -> C strings in section 04).
NVDM_WHITELIST = [
    'model_name','hpc_model_name','model_serial','model_color','model_destination',
    'model_battery_threshold','model_LR','tcx_eigen_value','fast_pair_account_key',
    'voice_language','voice_mlang','voice_ver','beep_guidance','assignable_btn',
    'assignable_btn_remote','sound_quality','auto_playback_stop',
    'touch_panel_disabled','power_saving','eq_preset','eq_manual','eq_custom1',
    'eq_custom2','dsee','sound_position','nc_asm_mode','nc_asm_step',
    'nc_atm_value','nc_is_optimized','codec_aac','codec_aptx','codec_aptx_ll',
    'codec_aptx_hd','codec_ldac','mvol_public','mvol_private',
    'test_auto_power_off','test_bt_power_off','test_ir_touch_sensor',
    'test_forced_touch_sensor','test_do_not_enter_rtc_mode','ecia_data',
    'test_at_async_log','test_main_app','test_ble_adv','model_usb_vendor_id',
    'model_product_id','model_vendor_id_source','model_easy_pairing_hash',
    'test_eco_timer','capability_counter','rho_on_off','ir_on_off','test_bt_api',
    'display_demo','gsound_mic_vol','gsound_sidetone_vol','refresh_reboot',
    'boot_option','last_hfp_addr','last_a2dp_addr','cradle_battery_capacity',
    'test_vp_disable','random_addr','avrcp_status','pick_counter','stc_enable',
    'stc_asm_mode','stc_sense_mode','stc_return_mode','stc_trans_time',
    'stc_return_time','device1_addr','device2_addr','avrcp_addr','multi_device',
    'recnt_addr','power_off_reason','test_nc_disable',
]
# MDR v1 system-parameter codes resolved from FUN_0823F188 / FUN_082401C8.
# GET is F6 <code> 00, SET is F8 <code> 01 <value>.
MDR_SYSTEM_PARAMS = {
    0x0c: 'voice guidance', 0x0d: 'assign_btn', 0x0e: 'assign_btn_remote',
    0x0f: 'sound quality', 0x10: 'auto playback stop', 0x17: 'DSEE',
    0x19: 'nc asm mode', 0x24: 'auto power off', 0x25: 'bt power off',
    0x2a: 'test at async log', 0x2c: 'test ble adv', 0x31: 'test eco timer',
    0x46: 'stc trans time', 0x47: 'stc return time',
}

def describe_nvdm_read(replies) -> str:
    """Formats 0xFF/6 replies; last reply holds group/item/value."""
    if not replies:
        return '  no replies'
    lines = []
    for i, reply in enumerate(replies):
        if len(reply) > 10 and reply[0] == 0xFF and reply[1] == 0x06:
            p = reply
            # ff 06 01 00 02 00 02 <glen> <group> <ilen> <item> <vlen:2> <value>
            gl = p[7]; group = p[8:8+gl].decode('ascii', 'replace')
            o = 8+gl; il = p[o]; o += 1
            item = p[o:o+il].decode('ascii', 'replace')
            o += il; vlen = int.from_bytes(p[o:o+2], 'big'); o += 2
            value = p[o:o+vlen]
            lines.append(f'  {group}/{item} = {value!r} (hex {value.hex()})')
        else:
            lines.append(f'  reply[{i}]: {reply.hex()}')
    return '\n'.join(lines)

# Plain-language labels and safety notes so the panel is usable without knowing
# the firmware protocol. Keys match NVDM_WHITELIST / MDR_SYSTEM_PARAMS above.
NVDM_LABELS = {
    "model_name": ("Model name", "Read-only device identity. Changing it can break the app's model detection."),
    "hpc_model_name": ("Model name (companion)", "Device identity used by the Sony app. Leave alone."),
    "model_serial": ("Serial number", "Read-only identity. Do not change."),
    "model_color": ("Colour code", "Identity field. Leave alone."),
    "model_destination": ("Region / destination", "Controls regional feature limits. Changing may disable features."),
    "model_battery_threshold": ("Battery threshold", "Internal battery calibration. Do not change without a battery tool."),
    "model_LR": ("Left/right variant", "Unit role. Do not change."),
    "tcx_eigen_value": ("Tencent calibration", "Voice-assistant calibration. Leave alone."),
    "fast_pair_account_key": ("Google Fast Pair key", "Pairing credential. Changing breaks Fast Pair."),
    "voice_language": ("Voice guide language", "Language of spoken prompts. Use a value observed with Sony Sound Connect."),
    "voice_mlang": ("Voice multilingual", "Secondary prompt language. Advanced."),
    "voice_ver": ("Voice pack version", "Installed voice pack. Advanced."),
    "beep_guidance": ("Beeps / feedback sounds", "Set to 0 to silence button beeps, 1 to restore. 1 byte: 0 or 1."),
    "assignable_btn": ("Button function (L)", "What the left/NC button does. Read first, then use a value you have seen. 0..8."),
    "assignable_btn_remote": ("Button function (R)", "What the right/custom button does. Read first, then use a value you have seen."),
    "sound_quality": ("Sound quality mode", "Audio priority. Use values observed in the Sony app."),
    "auto_playback_stop": ("Auto playback stop", "Pause music when you take the headphones off. 1 byte: 0 or 1."),
    "touch_panel_disabled": ("Touch panel off", "Disables touch gestures. Advanced."),
    "power_saving": ("Power saving", "Battery-saving mode. Advanced."),
    "eq_preset": ("EQ preset", "Named equalizer preset index. Advanced."),
    "eq_manual": ("Manual EQ", "Custom equalizer bytes. Advanced - prefer the Settings tab EQ controls."),
    "eq_custom1": ("Custom EQ 1", "Custom equalizer bytes. Advanced."),
    "eq_custom2": ("Custom EQ 2", "Custom equalizer bytes. Advanced."),
    "dsee": ("DSEE audio upscaling", "Set to 1 to enable, 0 to disable. Confirmed working on device."),
    "sound_position": ("Sound position", "360 Reality Audio position data. Advanced."),
    "nc_asm_mode": ("Noise-cancelling mode", "ANC/ambient mode index. Read first; do not guess."),
    "nc_asm_step": ("NC step table", "Internal ANC tuning table. Do not change."),
    "nc_atm_value": ("NC atmospheric value", "Internal ANC calibration. Do not change."),
    "nc_is_optimized": ("NC optimized flag", "Set by the Optimizer. Do not change by hand."),
    "codec_aac": ("AAC codec", "Codec support flag. Read-only in practice."),
    "codec_aptx": ("aptX codec", "Codec support flag. Read-only in practice."),
    "codec_aptx_ll": ("aptX Low Latency", "Codec support flag. Read-only in practice."),
    "codec_aptx_hd": ("aptX HD", "Codec support flag. Read-only in practice."),
    "codec_ldac": ("LDAC codec", "Codec support flag. Read-only in practice."),
    "mvol_public": ("Volume limit (public)", "Max volume for general use. Advanced."),
    "mvol_private": ("Volume limit (private)", "Max volume for a paired device. Advanced."),
    "test_auto_power_off": ("Auto power off", "Set to 0 to keep the headphones on when idle, 1 to allow sleep. Verified."),
    "test_bt_power_off": ("Bluetooth power off", "Internal test flag. Leave alone."),
    "test_ir_touch_sensor": ("IR touch sensor", "Wear-detection test flag. Leave alone."),
    "test_forced_touch_sensor": ("Forced touch sensor", "Wear-detection test flag. Leave alone."),
    "test_do_not_enter_rtc_mode": ("Sleep mode disable", "Controls low-power sleep at power-off. Advanced."),
    "ecia_data": ("Calibration data blob", "Large binary calibration block. Do not overwrite."),
    "test_at_async_log": ("AT async log", "Set to 1 to keep AT command logs; used for debugging."),
    "test_main_app": ("Main app flag", "Internal test flag. Leave alone."),
    "test_ble_adv": ("Bluetooth LE advertising", "Test flag for LE advertising. Leave alone."),
    "model_usb_vendor_id": ("USB vendor ID", "Identity field. Leave alone."),
    "model_product_id": ("USB product ID", "Identity field. Leave alone."),
    "model_vendor_id_source": ("Vendor ID source", "Identity field. Leave alone."),
    "model_easy_pairing_hash": ("Easy Pairing hash", "Pairing credential. Do not change."),
    "test_eco_timer": ("Eco timer", "Power-saving timer. Advanced."),
    "capability_counter": ("Capability counter", "Read-only feature tracking. Do not change."),
    "rho_on_off": ("RHO feature", "Internal feature flag. Leave alone."),
    "ir_on_off": ("IR sensor", "Wear-detection sensor flag. Leave alone."),
    "test_bt_api": ("Bluetooth test API", "Internal test flag. Leave alone."),
    "display_demo": ("Display demo mode", "Demo mode flag. Leave alone."),
    "gsound_mic_vol": ("Mic volume (voice)", "Voice-assistant microphone gain. Advanced."),
    "gsound_sidetone_vol": ("Sidetone volume", "Sidetone level for voice calls. Advanced."),
    "refresh_reboot": ("Reboot flag", "Reboot after write. Advanced."),
    "boot_option": ("Boot option", "Startup configuration. Advanced - wrong values can fail to boot."),
    "last_hfp_addr": ("Last call device", "History of the last hands-free device. Read-only in practice."),
    "last_a2dp_addr": ("Last music device", "History of the last music device. Read-only in practice."),
    "cradle_battery_capacity": ("Cradle battery", "Charging-case calibration. Leave alone."),
    "test_vp_disable": ("Voice prompts off", "Set to 1 to disable spoken prompts, 0 to restore. Verified."),
    "random_addr": ("Random Bluetooth address", "Privacy address. Changing affects pairing."),
    "avrcp_status": ("AVRCP status", "Bluetooth control status. Read-only in practice."),
    "pick_counter": ("Pick counter", "Internal counter. Do not change."),
    "stc_enable": ("Speak-to-chat", "Set to 1 to enable, 0 to disable. Verified with readback."),
    "stc_asm_mode": ("Speak-to-chat mode", "Speak-to-chat behaviour. Advanced."),
    "stc_sense_mode": ("Speak-to-chat sensitivity", "How easily speech is detected. Advanced."),
    "stc_return_mode": ("Speak-to-chat return", "When audio resumes after speech. Advanced."),
    "stc_trans_time": ("Speak-to-chat transition", "Delay before pausing. Advanced."),
    "stc_return_time": ("Speak-to-chat resume", "Delay before resuming. Advanced."),
    "device1_addr": ("Paired device 1", "Multipoint slot 1. Advanced."),
    "device2_addr": ("Paired device 2", "Multipoint slot 2. Advanced."),
    "avrcp_addr": ("AVRCP address", "Bluetooth control address. Read-only in practice."),
    "multi_device": ("Multipoint", "Allow two devices at once. 1 byte flag. Advanced."),
    "recnt_addr": ("Recent device", "Connection history. Read-only in practice."),
    "power_off_reason": ("Last power-off reason", "Debug history. Read-only in practice."),
    "test_nc_disable": ("ANC off at startup (test flag)", "Do not rely on this: writing 1 is accepted and reads back, but the power-off cache flush restores it to 0 on the next boot. Live test showed ANC still starts ON. Keep at 0."),
}
MDR_LABELS = {
    0x0c: ("Voice guidance setting", "1 byte: spoken prompts on/off."),
    0x0d: ("Button function (L)", "0..8. Read first; then use a value you have seen."),
    0x0e: ("Button function (R)", "0..8. Read first; then use a value you have seen."),
    0x0f: ("Sound quality", "Audio priority. Use a value observed in the Sony app."),
    0x10: ("Auto playback stop", "1 byte: pause when headphones removed."),
    0x17: ("DSEE", "1 byte: 1 on, 0 off. Verified."),
    0x19: ("NC mode", "Noise-cancelling mode index. Read first."),
    0x24: ("Auto power off", "1 byte: 1 allow sleep, 0 never sleep. Verified."),
    0x25: ("Bluetooth power off", "Internal flag. Leave alone."),
    0x2a: ("AT async log", "1 byte: keep AT logs for debugging."),
    0x2c: ("BLE advertising", "Internal flag. Leave alone."),
    0x31: ("Eco timer", "Power-saving timer. Advanced."),
    0x46: ("Speak-to-chat transition", "Delay before pausing. Advanced."),
    0x47: ("Speak-to-chat resume", "Delay before resuming. Advanced."),
}

def nvdm_label(item: str) -> str:
    """Return a plain-language label for an NVDM item, or the raw name."""
    return NVDM_LABELS.get(item, (item, ""))[0]

def nvdm_help(item: str) -> str:
    """Return a one-line explanation of what an NVDM item does."""
    return NVDM_LABELS.get(item, ("", "Advanced firmware item; read first, change only if you know the value."))[1]

MIN_FLASH_BATTERY = 50

MDR_SETTING_KEYS = list(cli.SETTING_KEYS) + [
    "eq-preset", "eq-bands", "voice-guidance"
]

ANC_CHOICES = [
    (AncMode.NOISE_CANCELLING, "Noise cancelling"),
    (AncMode.AMBIENT, "Ambient sound"),
    (AncMode.WIND, "Wind noise reduction"),
    (AncMode.OFF, "Off"),
]


def describe_anc(state: AmbientSoundState) -> str:
    """Human-readable ANC state, shared with the status panel."""
    text = dict(ANC_CHOICES)[state.mode]
    if state.mode is AncMode.AMBIENT:
        text += f" (level {state.ambient_level}, voice {'on' if state.focus_on_voice else 'off'})"
    return text


def battery_ok_for_flash(level: Optional[int]) -> bool:
    """Firmware installs are blocked below this battery level."""
    return level is not None and level >= MIN_FLASH_BATTERY


def capture_stdout(fn: Callable[..., int], *args: object, **kwargs: object) -> tuple[int, str]:
    """Runs an existing CLI workflow and returns ``(exit_code, printed_text)``."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*args, **kwargs)
    return int(rc), buf.getvalue()


def settings_command(
    mac: str, action: str, key: str, value: Optional[str] = None
) -> tuple[int, str]:
    """Read/write an MDR setting through the documented CLI workflow."""
    return capture_stdout(
        cli._run_settings_workflow, mac=mac, action=action, key=key, value=value
    )


def spatial_command(
    action: str, app_node: str = "spotify", azimuth: float = 60.0, gain: float = 1.0
) -> tuple[int, str]:
    """Status/start/stop of the experimental AeroSpatial pipeline."""
    return capture_stdout(
        cli._run_spatial_workflow,
        action=action,
        app_node=app_node,
        azimuth=azimuth,
        gain=gain,
    )


def dry_run_command(
    target_gain: float = 7.5,
    sample_rate: float = 48000.0,
    image_path: Optional[Path] = None,
    mac: Optional[str] = None,
) -> tuple[int, str]:
    """Zero-byte simulation using the read-only guard path.

    With ``image_path`` the simulation is fully offline. Without it, a real
    read-only RFCOMM transport is opened, used, and closed again.
    """
    if image_path is None:
        transport = cli._create_transport(mac=mac, mock=False)
        try:
            return capture_stdout(
                cli._run_dry_run_workflow,
                transport=transport,
                target_gain=target_gain,
                sample_rate=sample_rate,
                image_path=None,
            )
        finally:
            transport.close()
    return capture_stdout(
        cli._run_dry_run_workflow,
        transport=None,
        target_gain=target_gain,
        sample_rate=sample_rate,
        image_path=Path(image_path),
    )


def synthesize_words(target_gain: float, sample_rate: float = 48000.0) -> list[int]:
    """Bias words for the ANC coefficient injector, as a list of 32-bit ints."""
    coeff, _result = synthesize_optimizer_coeff(
        target_gain_db=target_gain, fs=sample_rate
    )
    return list(coeff.words)


def format_words(words: Sequence[int]) -> str:
    """Comma-separated 0x-prefixed words, ready for the injector's ``--words``."""
    return ", ".join(f"0x{w:08X}" for w in words)


def parse_words(text: str) -> list[int]:
    """Parse the injector's ten comma-separated words (hex or decimal)."""
    from tools.anc_coeff_inject import parse_words as _parse_words

    return _parse_words(text)


def format_replies(replies: Sequence[bytes]) -> str:
    """Format MDR 0xFF/6 replies for the log panel."""
    if not replies:
        return "  (no replies from the headset)"
    return "\n".join(f"  reply[{i}]: {reply.hex()}" for i, reply in enumerate(replies))


def parse_value(text: str, as_hex: bool) -> bytes:
    """Encode the NVDM item value entry as ASCII or raw hex bytes."""
    if as_hex:
        cleaned = text.strip().replace(" ", "")
        try:
            return bytes.fromhex(cleaned)
        except ValueError as exc:
            raise ValueError("Value is not valid hex (use pairs of hex digits)") from exc
    return text.encode("ascii")


def nvdm_payload_preview(group: str, item: str, value: bytes, write: bool) -> str:
    """Hex of the MDR 0xFF/6 frame, without sending anything to the headset."""
    from tools.mdr_nvdm_write import build_nvdm_read_payload, build_nvdm_write_payload

    payload = (
        build_nvdm_write_payload(group, item, value)
        if write
        else build_nvdm_read_payload(group, item)
    )
    return payload.hex()


def describe_nvdm_image(path: Path) -> str:
    """Short parse summary for a local NVDM backup file."""
    data = Path(path).read_bytes()
    partition = parse_nvdm_image(data, strict=False)
    lines = [
        f"File: {path}",
        f"Size: {len(data):,} bytes",
        f"PEBs: {len(partition.pebs)}",
        f"Active items: {len(partition.active_items)}",
        f"Corrupted items: {len(partition.corrupted_items)}",
    ]
    coeff = partition.get_value("config", "optimizer_coeff")
    if coeff is not None and len(coeff) == OPTIMIZER_COEFF_SIZE:
        words = OptimizerCoefficient.unpack(coeff).words
        label = "identity" if OptimizerCoefficient.unpack(coeff).is_identity else "custom"
        lines.append(f"config/optimizer_coeff ({label}): {format_words(words)}")
    return "\n".join(lines)
