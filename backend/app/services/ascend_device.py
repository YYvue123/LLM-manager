"""Local Ascend inventory from the driver, keyed by physical card and chip."""

import re
import shutil
import subprocess
from pathlib import Path

from app.config import settings

_CARD = re.compile(r"^\s*(\d+)\s+(\S+)\s*$")
_CHIP = re.compile(r"^\s*(\d+)(?:\s+\d+)?\s*$")
_BUS = re.compile(r"\b[\da-fA-F]{4,8}:[\da-fA-F]{2}:[\da-fA-F]{2}\.[0-7]\b")
_MEMORY = re.compile(r"(\d+)\s*/\s*(\d+)")
_PROCESS = re.compile(r"^\s*(\d+)\s+(\d+)\s*\|\s*(\d+)\s*\|\s*([^|]*?)\s*\|\s*(\d+)\s*(?:\|[^|]*)?$")
_MAPPING = re.compile(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s+\S", re.MULTILINE)
_NO_PROCESSES = re.compile(r"No running processes found in NPU\s+(\d+)", re.IGNORECASE)


def parse_ascend_inventory(info: str, mapping: str) -> list[dict]:
    logical_ids = {(int(card), int(chip)): int(logical) for card, chip, logical in _MAPPING.findall(mapping)}
    devices = {}
    processes = {}
    process_cards = {int(card) for card in _NO_PROCESSES.findall(info)}
    card_id = None
    hbm = "HBM-Usage" in info
    for line in info.splitlines():
        row = line.strip().strip("|")
        process = _PROCESS.fullmatch(row)
        if process:
            card, chip, pid, name, used = process.groups()
            key = int(card), int(chip)
            process_cards.add(key[0])
            processes.setdefault(key, []).append(dict(pid=int(pid), name=name, memory_used_mb=int(used)))
            continue
        fields = row.split("|")
        if len(fields) < 3:
            continue
        card = _CARD.fullmatch(fields[0])
        if card and not _BUS.search(fields[1]):
            card_id, name = int(card[1]), card[2]
            health = fields[1].strip()
            power, temperature, *_ = fields[2].split() + [None, None]
            continue
        chip = _CHIP.fullmatch(fields[0])
        if card_id is None or not chip or not _BUS.search(fields[1]):
            continue
        key = card_id, int(chip[1])
        if key not in logical_ids:
            continue
        metrics = fields[2]
        memory = _MEMORY.findall(metrics)
        # The summary column order is DDR, then HBM on cards which report both.
        # Use HBM only when the header says the final memory column represents HBM.
        if hbm:
            memory = memory[-1:] if len(memory) >= 2 else []
        valid_memory = [(int(used), int(total)) for used, total in memory if 0 <= int(used) <= int(total) and int(total) > 0]
        used, total = valid_memory[0] if valid_memory else (None, None)
        devices[key] = dict(
            vendor="ascend", runtime_index=logical_ids[key], card_id=key[0], chip_id=key[1],
            name=f"Ascend {name}", health=health, bus_id=fields[1].strip(),
            power_w=_number(power), temperature_c=_number(temperature),
            utilization_percent=_number(metrics.split()[0]) if metrics.split() else None,
            memory_used_mb=used, memory_total_mb=total,
            memory_free_mb=total - used if total is not None else None,
            memory_percent=round(100 * used / total) if total else None,
        )
    if not devices or set(devices) != set(logical_ids) or len(set(logical_ids.values())) != len(logical_ids):
        raise ValueError("npu-smi returned incomplete or ambiguous chip inventory")
    ordered = sorted(devices, key=logical_ids.__getitem__)
    return [
        dict(devices[key], index=index, processes=processes.get(key, []),
             processes_available=key[0] in process_cards)
        for index, key in enumerate(ordered)
    ]


def _number(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def read_ascend_devices() -> list[dict]:
    smi = settings.NPU_SMI_PATH or shutil.which("npu-smi")
    if not smi:
        smi = next((path for path in ("/usr/local/bin/npu-smi", "/usr/bin/npu-smi") if Path(path).is_file()), None)
    if not smi:
        raise FileNotFoundError("npu-smi not found")
    info, mapping = [
        subprocess.run([smi, *args], capture_output=True, text=True, errors="replace",
                       check=True, timeout=8).stdout
        for args in (("info",), ("info", "-m"))
    ]
    return parse_ascend_inventory(info, mapping)


def ascend_device_idle(device: dict) -> bool:
    return (
        device.get("health") == "OK"
        and device.get("processes_available", False)
        and not device.get("processes")
        and device.get("memory_free_mb") is not None
        and device["memory_free_mb"] > 0
        and device.get("utilization_percent") == 0
    )
