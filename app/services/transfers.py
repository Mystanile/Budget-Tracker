"""Transfers — money moving between your own accounts.

Stored as two linked transaction rows sharing a transfer_group_id: a negative
leg leaving the source and a positive leg arriving at the destination. That
keeps an account's balance a plain SUM(amount_cents) with no special cases.

The cost of that choice is an invariant to protect: every group must hold
exactly two legs summing to zero. This module is the only place transfers are
written, so it is the only place that invariant can be broken — which is why
both rows go in under a single commit, and why editing a lone leg is refused
elsewhere.

A transfer is never spending. Paying a credit card repays purchases that were
already recorded as expenses; counting the payment again would double-count it.
"""

import uuid
from datetime import date

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.schemas import TransferCreate


class MalformedTransferGroup(Exception):
    """A transfer group did not hold exactly two balanced legs."""


def _split_legs(legs: list[Transaction]) -> tuple[Transaction, Transaction]:
    """Separate a group into (outgoing, incoming), rejecting anything odd."""
    if len(legs) != 2:
        raise MalformedTransferGroup(f"expected 2 legs, found {len(legs)}")

    outgoing = [leg for leg in legs if leg.amount_cents < 0]
    incoming = [leg for leg in legs if leg.amount_cents > 0]
    if len(outgoing) != 1 or len(incoming) != 1:
        raise MalformedTransferGroup("a transfer needs one leg out and one leg in")
    if outgoing[0].amount_cents + incoming[0].amount_cents != 0:
        raise MalformedTransferGroup("the two legs do not sum to zero")

    return outgoing[0], incoming[0]


def to_summary(legs: list[Transaction]) -> dict:
    """Present a two-row group as the single event it represents."""
    outgoing, incoming = _split_legs(legs)
    return {
        "transfer_group_id": outgoing.transfer_group_id,
        "from_account_id": outgoing.account_id,
        "from_account_name": outgoing.account_name,
        "to_account_id": incoming.account_id,
        "to_account_name": incoming.account_name,
        # Reported positive. The signs are a storage detail.
        "amount_cents": incoming.amount_cents,
        "occurred_on": incoming.occurred_on,
        "description": incoming.description,
        "goal_id": incoming.goal_id,
        "goal_name": incoming.goal_name,
        "created_at": incoming.created_at,
    }


def create(session: Session, data: TransferCreate) -> list[Transaction]:
    """Write both legs of a transfer.

    The caller supplies a positive amount; the signs are derived here. Doing it
    in one place means no caller can get the direction backwards.

    Both rows are added and committed together, so a failure part-way leaves
    nothing behind rather than a stranded half-transfer.
    """
    group_id = str(uuid.uuid4())

    outgoing = Transaction(
        account_id=data.from_account_id,
        type="transfer",
        amount_cents=-data.amount_cents,
        occurred_on=data.occurred_on,
        description=data.description,
        transfer_group_id=group_id,
    )
    incoming = Transaction(
        account_id=data.to_account_id,
        type="transfer",
        amount_cents=data.amount_cents,
        occurred_on=data.occurred_on,
        description=data.description,
        transfer_group_id=group_id,
        # The goal tag goes on the arriving leg only. Money landing is what
        # counts toward a goal; money leaving is not a contribution.
        goal_id=data.goal_id,
    )

    session.add_all([outgoing, incoming])
    session.commit()
    session.refresh(outgoing)
    session.refresh(incoming)
    return [outgoing, incoming]


def get_group(session: Session, group_id: str) -> list[Transaction] | None:
    legs = list(
        session.scalars(
            select(Transaction).where(Transaction.transfer_group_id == group_id)
        ).unique()
    )
    return legs or None


def delete_group(session: Session, group_id: str) -> bool:
    """Delete every leg of a transfer. Returns False if the group did not exist.

    Whole groups only — removing one leg would leave the other stranded and
    silently wrong. Transfers are not editable, so correcting one means
    deleting it and creating a replacement.
    """
    legs = get_group(session, group_id)
    if legs is None:
        return False

    for leg in legs:
        session.delete(leg)
    session.commit()
    return True


def list_groups(
    session: Session,
    account_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[list[Transaction]], int]:
    """Return a page of transfer groups, newest first, and the total count.

    Pagination applies to *groups*, not rows — otherwise a page boundary could
    fall between two legs of the same transfer.
    """
    filters = [Transaction.transfer_group_id.is_not(None)]
    if date_from is not None:
        filters.append(Transaction.occurred_on >= date_from)
    if date_to is not None:
        filters.append(Transaction.occurred_on <= date_to)
    if account_id is not None:
        # Either leg touching the account makes the whole transfer a match.
        member_of = select(Transaction.transfer_group_id).where(
            Transaction.account_id == account_id,
            Transaction.transfer_group_id.is_not(None),
        )
        filters.append(Transaction.transfer_group_id.in_(member_of))

    grouped = (
        select(
            Transaction.transfer_group_id.label("group_id"),
            func.min(Transaction.occurred_on).label("occurred_on"),
            func.min(Transaction.id).label("first_id"),
        )
        .where(*filters)
        .group_by(Transaction.transfer_group_id)
    )

    total = session.scalar(select(func.count()).select_from(grouped.subquery())) or 0

    page = session.execute(
        grouped.order_by(desc("occurred_on"), desc("first_id")).limit(limit).offset(offset)
    ).all()
    group_ids = [row.group_id for row in page]
    if not group_ids:
        return [], total

    legs = session.scalars(
        select(Transaction).where(Transaction.transfer_group_id.in_(group_ids))
    ).unique()

    by_group: dict[str, list[Transaction]] = {}
    for leg in legs:
        by_group.setdefault(leg.transfer_group_id, []).append(leg)

    # Rebuilt in the page's order, which the IN clause above does not preserve.
    return [by_group[group_id] for group_id in group_ids], total
