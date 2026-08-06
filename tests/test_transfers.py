"""The transfer invariant.

A transfer is stored as two rows sharing a group id. Every group must hold
exactly two legs summing to zero — that is what keeps an account's balance a
plain SUM(amount_cents) with no special cases. These tests exist because
nothing else enforces it: the database cannot express "exactly two rows".
"""

from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import Transaction
from app.schemas import TransactionUpdate, TransferCreate
from app.services import transfers
from app.services.transactions import TransferLegNotEditable
from app.services.transactions import delete as delete_transaction
from app.services.transactions import update as update_transaction


def malformed_group_count(session) -> int:
    """Groups that do not hold exactly two legs summing to zero."""
    grouped = (
        select(Transaction.transfer_group_id)
        .where(Transaction.transfer_group_id.is_not(None))
        .group_by(Transaction.transfer_group_id)
        .having((func.count() != 2) | (func.sum(Transaction.amount_cents) != 0))
    )
    return len(session.execute(grouped).all())


def balance(session, account) -> int:
    return session.scalar(
        select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
            Transaction.account_id == account.id
        )
    )


def a_transfer(source, destination, cents=30_000, goal=None):
    return TransferCreate(
        from_account_id=source.id,
        to_account_id=destination.id,
        amount_cents=cents,
        occurred_on=date(2026, 8, 6),
        description="Test transfer",
        goal_id=goal.id if goal else None,
    )


def test_a_transfer_writes_two_legs_summing_to_zero(session, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")

    legs = transfers.create(session, a_transfer(source, destination))

    assert len(legs) == 2
    assert sum(leg.amount_cents for leg in legs) == 0
    assert len({leg.transfer_group_id for leg in legs}) == 1
    assert malformed_group_count(session) == 0


def test_the_caller_gives_a_positive_amount_and_the_signs_are_derived(session, make):
    """Direction is expressed once, by which account is source. No caller can
    get both legs pointing the same way."""
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")

    transfers.create(session, a_transfer(source, destination, cents=30_000))

    assert balance(session, source) == -30_000
    assert balance(session, destination) == 30_000


def test_paying_a_credit_card_reduces_the_debt_and_leaves_net_worth_alone(session, make):
    """The case the whole two-legged design exists for."""
    chequing = make.account("Chequing")
    card = make.account("Visa", type="credit_card")
    make.transaction(card, "adjustment", -52_584, date(2026, 8, 1))

    before = balance(session, chequing) + balance(session, card)
    transfers.create(session, a_transfer(chequing, card, cents=30_000))
    after = balance(session, chequing) + balance(session, card)

    assert balance(session, card) == -22_584
    assert after == before, "moving your own money must not change net worth"


def test_the_goal_tag_lands_on_the_arriving_leg_only(session, make):
    """Money landing is a contribution; money leaving is not."""
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    goal = make.goal("Emergency Fund")

    legs = transfers.create(session, a_transfer(source, destination, goal=goal))

    outgoing = next(leg for leg in legs if leg.amount_cents < 0)
    incoming = next(leg for leg in legs if leg.amount_cents > 0)
    assert outgoing.goal_id is None
    assert incoming.goal_id == goal.id


def test_a_transfer_to_the_same_account_is_rejected(session, make):
    account = make.account("Chequing")

    with pytest.raises(ValidationError):
        TransferCreate(
            from_account_id=account.id,
            to_account_id=account.id,
            amount_cents=1_000,
            occurred_on=date(2026, 8, 6),
        )


def test_a_zero_or_negative_transfer_is_rejected(session, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")

    for amount in (0, -100):
        with pytest.raises(ValidationError):
            TransferCreate(
                from_account_id=source.id,
                to_account_id=destination.id,
                amount_cents=amount,
                occurred_on=date(2026, 8, 6),
            )


def test_a_failed_transfer_leaves_nothing_behind(session, make):
    """Both rows go in under one commit, so a failure cannot strand a leg."""
    source = make.account("Chequing")

    with pytest.raises(IntegrityError):
        transfers.create(
            session,
            TransferCreate(
                from_account_id=source.id,
                to_account_id=999_999,  # does not exist
                amount_cents=5_000,
                occurred_on=date(2026, 8, 6),
            ),
        )
    session.rollback()

    assert session.scalar(select(func.count()).select_from(Transaction)) == 0


def test_deleting_a_transfer_removes_both_legs(session, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    legs = transfers.create(session, a_transfer(source, destination))
    group_id = legs[0].transfer_group_id

    assert transfers.delete_group(session, group_id) is True

    assert session.scalar(select(func.count()).select_from(Transaction)) == 0
    assert balance(session, source) == 0
    assert balance(session, destination) == 0


def test_deleting_a_missing_group_reports_it_rather_than_raising(session):
    assert transfers.delete_group(session, "not-a-real-group") is False


def test_a_single_leg_cannot_be_deleted(session, make):
    """Removing one leg would leave the other stranded and the ledger wrong."""
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    legs = transfers.create(session, a_transfer(source, destination))

    with pytest.raises(TransferLegNotEditable):
        delete_transaction(session, legs[0].id)

    assert session.scalar(select(func.count()).select_from(Transaction)) == 2
    assert malformed_group_count(session) == 0


def test_a_single_leg_cannot_be_edited(session, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    legs = transfers.create(session, a_transfer(source, destination))

    with pytest.raises(TransferLegNotEditable):
        update_transaction(session, legs[0].id, TransactionUpdate(amount_cents=-1))

    assert malformed_group_count(session) == 0


def test_reading_a_group_back_presents_it_as_one_event(session, make):
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    legs = transfers.create(session, a_transfer(source, destination, cents=12_345))

    summary = transfers.to_summary(transfers.get_group(session, legs[0].transfer_group_id))

    assert summary["from_account_name"] == "Chequing"
    assert summary["to_account_name"] == "Savings"
    assert summary["amount_cents"] == 12_345, "reported positive; signs are storage detail"


def test_a_corrupted_group_is_reported_rather_than_smoothed_over(session, make):
    """Should be unreachable. If the invariant ever breaks, it must be loud."""
    account = make.account("Chequing")
    orphan = make.transaction(
        account, "transfer", -5_000, date(2026, 8, 6), transfer_group_id="lonely"
    )

    with pytest.raises(transfers.MalformedTransferGroup):
        transfers.to_summary([orphan])


def test_listing_pages_by_group_never_splits_a_pair(session, make):
    """Paging the underlying rows would eventually cut between two legs."""
    source = make.account("Chequing")
    destination = make.account("Savings", type="savings")
    for _ in range(5):
        transfers.create(session, a_transfer(source, destination))

    groups, total = transfers.list_groups(session, limit=3)

    assert total == 5, "the count is of transfers, not of rows"
    assert len(groups) == 3
    assert all(len(group) == 2 for group in groups)
