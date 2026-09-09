"""Dataset version lineage helpers."""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Dataset, Task


def bump_version(version: str | None) -> str:
    text = (version or "").strip() or "v1.0"
    match = re.match(r"^[vV]?(\d+)(?:\.(\d+))?", text)
    if not match:
        return "v1.1"
    major = int(match.group(1))
    minor = int(match.group(2) or 0)
    return f"v{major}.{minor + 1}"


def quality_label(code: str | None) -> str:
    return {"draft": "草稿", "reviewed": "已复核", "production": "生产可用"}.get(code or "", code or "-")


async def resolve_parent_and_version(
    db: AsyncSession,
    *,
    name: str,
    parent_id: int | None,
    version: str | None,
) -> tuple[int | None, str, str]:
    parent = None
    if parent_id:
        parent = await db.get(Dataset, parent_id)
        if not parent:
            raise ValueError("父数据集不存在")
    elif name:
        parent = (
            await db.execute(
                select(Dataset).where(Dataset.name == name).order_by(Dataset.id.desc()).limit(1)
            )
        ).scalars().first()
    next_version = (version or "").strip()
    if not next_version:
        next_version = bump_version(parent.version) if parent else "v1.0"
    lineage = ""
    if parent:
        prefix = (parent.lineage or "").strip()
        piece = f"#{parent.id}:{parent.version}"
        lineage = f"{prefix} > {piece}".strip(" >") if prefix else piece
    return (parent.id if parent else None), next_version, lineage


async def build_lineage_graph(db: AsyncSession, dataset: Dataset) -> dict:
    ancestors = []
    current = dataset
    seen = set()
    while getattr(current, "parent_id", None) and current.parent_id not in seen:
        seen.add(current.parent_id)
        parent = await db.get(Dataset, current.parent_id)
        if not parent:
            break
        ancestors.append(_brief(parent))
        current = parent
    ancestors.reverse()

    children_rows = (
        await db.execute(select(Dataset).where(Dataset.parent_id == dataset.id).order_by(Dataset.id.asc()))
    ).scalars().all()
    children = [_brief(d) for d in children_rows]

    tasks = (
        await db.execute(
            select(Task.id, Task.name, Task.status)
            .where((Task.dataset_id == dataset.id) | (Task.val_dataset_id == dataset.id))
            .order_by(Task.id.desc())
            .limit(20)
        )
    ).all()
    used_by = [{"id": tid, "name": tname, "status": tstatus} for tid, tname, tstatus in tasks]
    return {
        "ancestors": ancestors,
        "current": _brief(dataset),
        "children": children,
        "used_by_tasks": used_by,
        "lineage": dataset.lineage or "",
        "quality_status": getattr(dataset, "quality_status", "") or "draft",
        "quality_label": quality_label(getattr(dataset, "quality_status", None)),
        "quality_notes": getattr(dataset, "quality_notes", "") or "",
    }


def _brief(d: Dataset) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "version": d.version,
        "sample_count": d.sample_count,
        "quality_status": getattr(d, "quality_status", "") or "draft",
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }
