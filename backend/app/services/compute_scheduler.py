"""
算力调度：为任务选择满足 gpu_count/labels 的在线节点，无可用节点时保持 pending。
支持 Mock 节点（无真实卡时仍可分配）。
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ComputeNode, Task


async def find_node_for_task(
    db: AsyncSession,
    gpu_count: int,
    labels_required: list[str] | None = None,
    vendor: str | None = None,
) -> ComputeNode | None:
    """
    选择一台满足条件的在线节点：device_count >= gpu_count，标签包含 labels_required（若指定），vendor 匹配（若指定）。
    策略：优先选负载低的（暂无实时负载则按 device_count 升序）。
    """
    q = select(ComputeNode).where(ComputeNode.status == "online")
    if gpu_count > 0:
        q = q.where(ComputeNode.device_count >= gpu_count)
    if vendor:
        q = q.where(ComputeNode.vendor == vendor)
    result = await db.execute(q.order_by(ComputeNode.device_count.asc()))
    nodes = result.scalars().all()
    if not nodes:
        return None
    import json
    labels_required = labels_required or []
    for n in nodes:
        try:
            node_labels = json.loads(n.labels or "[]")
            if isinstance(node_labels, list) and all(l in node_labels for l in labels_required):
                return n
        except Exception:
            if not labels_required:
                return n
    if not labels_required:
        return nodes[0]
    return None


async def assign_task_to_node(db: AsyncSession, task: Task, node: ComputeNode | None) -> None:
    """将任务的 assigned_node_id 设为 node.id，并 flush。"""
    task.assigned_node_id = node.id if node else None
    await db.flush()
