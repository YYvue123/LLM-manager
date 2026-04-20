"""生成多模态演示数据集：JSONL + 真实 png/wav/(可选 mp4)，并写入 datasets 表。"""
from __future__ import annotations

import json
import math
import os
import struct
import subprocess
import zlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Dataset

SEED_FOLDER = "seed_datasets/mm50_eval"
DATASET_NAME = "多模态对比评估演示集(50条)"
JSONL_NAME = "samples.jsonl"
ASSETS_SUB = "assets"
# 与对比评估演示任务一致：无 ffmpeg 时仍保证有可播视频样本
SEED_VIDEO_FALLBACK_URL = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"
DATASET_VERSION = "v1.1-mm-video"


def _write_png_rgb(path: Path, width: int, height: int, rgb: tuple[int, int, int]) -> None:
    """无第三方库写纯色 PNG。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    r, g, b = rgb
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for _ in range(width):
            raw.extend([r, g, b])
    compressor = zlib.compressobj()
    compressed = compressor.compress(bytes(raw)) + compressor.flush()

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    path.write_bytes(png)


def _write_wav_beep(path: Path, seconds: float = 0.25, freq: float = 523.25) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fr = 22050
    n = int(seconds * fr)
    import wave

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fr)
        for i in range(n):
            v = int(32767 * 0.25 * math.sin(2 * math.pi * freq * i / fr))
            w.writeframes(struct.pack("<h", v))


def _try_write_mp4(path: Path) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=320x240:d=1",
                "-pix_fmt",
                "yuv420p",
                str(path),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        return path.is_file() and path.stat().st_size > 0
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False


def _build_jsonl_lines(assets_prefix: str, has_local_mp4: bool) -> list[dict]:
    """50 条样本；mod 3 为纯视频，mod 4 为图+音+视频，其余与原先类似。"""
    rows = []
    palettes = [(200, 60, 60), (60, 160, 80), (60, 100, 200)]
    vid_local = f"{assets_prefix}/clip.mp4" if has_local_mp4 else None
    vid_ref = vid_local or SEED_VIDEO_FALLBACK_URL

    for i in range(50):
        mod = i % 5
        img_in = f"{assets_prefix}/in_{mod % 3}.png"
        img_out = f"{assets_prefix}/out_{mod % 3}.png"
        aud = f"{assets_prefix}/chime.wav"
        base_text = f"[样本{i+1:02d}] 根据多模态输入给出检修/操作结论。"
        out_text = (
            f"参考答案：指示灯与声学提示表明为「{['告警','正常','待确认','维护','离线'][mod]}」类状态；"
            f"建议对照手册 §{i % 9 + 1} 执行检查。"
        )
        row: dict = {
            "instruction": base_text,
            "category": "multimodal_lab",
            "scene": ["cockpit", "hangar", "dispatch", "manual_qa", "telegraph"][i % 5],
        }
        if mod == 0:
            row["modality"] = "image+audio"
            row["input_image"] = img_in
            row["input_audio"] = aud
            row["input_video"] = None
            row["output"] = {"text": out_text, "image": img_out, "audio": aud, "video": None}
        elif mod == 1:
            row["modality"] = "image"
            row["input_image"] = img_in
            row["input_audio"] = None
            row["input_video"] = None
            row["output"] = {"text": out_text, "image": img_out, "audio": None, "video": None}
        elif mod == 2:
            row["modality"] = "audio"
            row["input_image"] = None
            row["input_audio"] = aud
            row["input_video"] = None
            row["output"] = {"text": out_text, "image": None, "audio": aud, "video": None}
        elif mod == 3:
            row["modality"] = "video"
            row["input_image"] = None
            row["input_audio"] = None
            row["input_video"] = vid_ref
            row["output"] = {"text": out_text, "image": img_out, "audio": None, "video": vid_ref}
        else:
            row["modality"] = "image+audio+video"
            row["input_image"] = img_in
            row["input_audio"] = aud
            row["input_video"] = vid_ref
            row["output"] = {"text": out_text, "image": img_out, "audio": aud, "video": vid_ref}
        rows.append(row)
    return rows


async def ensure_multimodal_eval_dataset(db: AsyncSession) -> int | None:
    """创建或升级同名数据集（版本变化时重写 JSONL/资源）。返回 dataset id。"""
    r = await db.execute(select(Dataset).where(Dataset.name == DATASET_NAME))
    existing = r.scalar_one_or_none()
    if existing and getattr(existing, "version", "") == DATASET_VERSION:
        fp = getattr(existing, "file_path", "") or ""
        if fp and os.path.isfile(fp):
            return existing.id
        # 版本已标记升级但文件丢失或路径失效（迁移目录等）：继续向下重写

    root = Path(settings.UPLOAD_DIR).resolve() / SEED_FOLDER
    assets = root / ASSETS_SUB
    root.mkdir(parents=True, exist_ok=True)

    for idx, rgb in enumerate([(200, 70, 70), (70, 180, 90), (80, 120, 220)]):
        _write_png_rgb(assets / f"in_{idx}.png", 160, 100, rgb)
        _write_png_rgb(
            assets / f"out_{idx}.png",
            160,
            100,
            (min(255, rgb[0] + 40), min(255, rgb[1] + 30), rgb[2]),
        )
    _write_wav_beep(assets / "chime.wav", 0.35, 440.0)
    has_local_mp4 = _try_write_mp4(assets / "clip.mp4")

    prefix = f"{SEED_FOLDER}/{ASSETS_SUB}".replace("\\", "/")
    lines = _build_jsonl_lines(prefix, has_local_mp4)
    jsonl_path = root / JSONL_NAME
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for row in lines:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    size = jsonl_path.stat().st_size
    abs_path = str(jsonl_path.resolve())

    if existing:
        existing.file_path = abs_path
        existing.file_size = size
        existing.version = DATASET_VERSION
        existing.description = "演示50条：图/音/视频，每5条约2条含视频；无ffmpeg时视频为公网MP4 URL。"
        existing.sample_count = 50
        await db.flush()
        return existing.id

    ds = Dataset(
        name=DATASET_NAME,
        description=(
            "演示用：50 条，含 text/image/audio/video；"
            "本地 clip.mp4（若已生成）或公网可播 MP4 作视频字段。"
        ),
        file_path=abs_path,
        file_size=size,
        version=DATASET_VERSION,
        sample_count=50,
        created_by=None,
    )
    db.add(ds)
    await db.flush()
    return ds.id
