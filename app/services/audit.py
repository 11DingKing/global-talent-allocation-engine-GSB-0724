from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.models import AuditLog


def record(
    db: Session,
    entity_type: str,
    entity_id: int,
    action: str,
    old_values: Optional[dict[str, Any]] = None,
    new_values: Optional[dict[str, Any]] = None,
) -> None:
    """Append an audit entry (does not commit; caller controls the transaction)."""
    db.add(
        AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            old_values=old_values,
            new_values=new_values,
        )
    )
