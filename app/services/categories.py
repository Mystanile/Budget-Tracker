"""Category business logic."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category
from app.schemas import CategoryCreate, CategoryUpdate


def list_all(session: Session, kind: str | None = None) -> list[Category]:
    statement = select(Category).order_by(Category.kind, Category.name)
    if kind is not None:
        statement = statement.where(Category.kind == kind)
    return list(session.scalars(statement))


def get(session: Session, category_id: int) -> Category | None:
    return session.get(Category, category_id)


def create(session: Session, data: CategoryCreate) -> Category:
    category = Category(name=data.name, kind=data.kind)
    session.add(category)
    session.commit()
    session.refresh(category)
    return category


def update(session: Session, category_id: int, data: CategoryUpdate) -> Category | None:
    category = session.get(Category, category_id)
    if category is None:
        return None

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(category, field, value)

    session.commit()
    session.refresh(category)
    return category


def delete(session: Session, category_id: int) -> bool:
    """Delete a category. Returns False if it did not exist.

    Raises IntegrityError if transactions still reference it. Its budget rows
    cascade away, since a limit for a category that no longer exists is noise.
    """
    category = session.get(Category, category_id)
    if category is None:
        return False

    session.delete(category)
    session.commit()
    return True
