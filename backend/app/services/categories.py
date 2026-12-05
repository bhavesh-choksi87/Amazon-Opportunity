from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProductCategory


def descendant_ids(db: Session, external_id: str, max_nodes: int = 5000) -> set[str]:
    """The category plus every stored descendant (only levels already loaded are known)."""
    children: dict[str, list[str]] = {}
    for cid, parent in db.execute(select(ProductCategory.external_id, ProductCategory.parent_external_id)):
        if parent:
            children.setdefault(parent, []).append(cid)
    out, stack = {external_id}, [external_id]
    while stack and len(out) < max_nodes:
        for child in children.get(stack.pop(), []):
            if child not in out:
                out.add(child)
                stack.append(child)
    return out
