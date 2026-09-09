"""Training task status helpers shared by list APIs and the workbench."""

ACTIVE_TASK_STATUSES = ("pending", "preparing", "running", "finalizing", "stopping")


def parse_task_status_filter(status: str | None) -> list[str]:
    """Parse a list-page status query.

    ``active`` matches the workbench "in progress" card: pending / preparing /
    running / finalizing / stopping. Comma-separated values are also accepted.
    """
    text = (status or "").strip()
    if not text:
        return []
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if parts == ["active"]:
        return list(ACTIVE_TASK_STATUSES)
    return parts
