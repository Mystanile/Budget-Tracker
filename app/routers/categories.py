"""HTTP routes for categories."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError

from app.dependencies import SessionDep
from app.schemas import CategoryCreate, CategoryKind, CategoryRead, CategoryUpdate
from app.services import categories

router = APIRouter(prefix="/api/categories", tags=["Categories"])


@router.get("", response_model=list[CategoryRead])
def list_categories(
    session: SessionDep,
    kind: Annotated[CategoryKind | None, Query(description="Filter by expense or income.")] = None,
) -> list[CategoryRead]:
    return categories.list_all(session, kind=kind)


@router.post("", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(data: CategoryCreate, session: SessionDep) -> CategoryRead:
    try:
        return categories.create(session, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A {data.kind} category named {data.name!r} already exists.",
        ) from exc


@router.get("/{category_id}", response_model=CategoryRead)
def get_category(category_id: int, session: SessionDep) -> CategoryRead:
    category = categories.get(session, category_id)
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No category with id {category_id}.",
        )
    return category


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(category_id: int, data: CategoryUpdate, session: SessionDep) -> CategoryRead:
    try:
        category = categories.update(session, category_id, data)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another category of that kind already has that name.",
        ) from exc

    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No category with id {category_id}.",
        )
    return category


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, session: SessionDep) -> None:
    try:
        deleted = categories.delete(session, category_id)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This category still has transactions. Deactivate it instead.",
        ) from exc

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No category with id {category_id}.",
        )
