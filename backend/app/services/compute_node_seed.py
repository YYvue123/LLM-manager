"""用本机真实加速卡初始化算力节点，并清掉旧的 4 卡 NVIDIA 占位数据。"""
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ComputeNode
from app.services.device_info import is_local_compute_host
from app.services.real_model_env import discover_local_node


def is_hardcoded_nvidia_placeholder(node: ComputeNode) -> bool:
    """首次初始化曾写入的「本地节点 / nvidia / 4 卡」，不是硬件探测结果。"""
    labels = (node.labels or "").strip()
    capacity = (node.capacity or "").strip()
    return (
        (node.name or "") == "本地节点"
        and (node.vendor or "nvidia") == "nvidia"
        and int(node.device_count or 0) == 4
        and int(node.port or 0) == 0
        and labels in {"", "[]"}
        and capacity in {"", "{}"}
        and is_local_compute_host(node.host)
    )


async def ensure_real_compute_nodes(db: AsyncSession) -> None:
    discovered = await discover_local_node()
    present = {item["vendor"] for item in discovered}
    existing = (await db.scalars(select(ComputeNode))).all()
    for node in existing:
        if is_hardcoded_nvidia_placeholder(node) and node.vendor not in present:
            await db.delete(node)
    await db.flush()
    remaining = (await db.scalars(select(ComputeNode))).all()
    for item in discovered:
        if any(
            node.vendor == item["vendor"] and is_local_compute_host(node.host)
            for node in remaining
        ):
            continue
        db.add(ComputeNode(
            name=item["name"],
            host=item["host"],
            port=item.get("port") or 0,
            vendor=item["vendor"],
            device_count=item["device_count"],
            labels=json.dumps(item.get("labels") or []),
            status=item.get("status") or "online",
            capacity=json.dumps(item.get("capacity") or {}),
        ))
    await db.commit()
