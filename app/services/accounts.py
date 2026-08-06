"""Account business logic.

Nothing in this module imports FastAPI or knows that HTTP exists. It takes a
session and plain data, and returns model objects or None. That is what makes
the view layer replaceable later without touching the application.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account
from app.schemas import AccountCreate, AccountUpdate


def list_all(session: Session) -> list[Account]:
    return list(session.scalars(select(Account).order_by(Account.name)))


def get(session: Session, account_id: int) -> Account | None:
    return session.get(Account, account_id)


def create(session: Session, data: AccountCreate) -> Account:
    account = Account(name=data.name, type=data.type)
    session.add(account)
    session.commit()
    # is_active and created_at are filled in by the database, not by Python,
    # so the object in memory does not know them until it is reloaded.
    session.refresh(account)
    return account


def update(session: Session, account_id: int, data: AccountUpdate) -> Account | None:
    account = session.get(Account, account_id)
    if account is None:
        return None

    # exclude_unset: only fields the client actually sent. Without it, every
    # omitted field would be overwritten with None.
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(account, field, value)

    session.commit()
    session.refresh(account)
    return account


def delete(session: Session, account_id: int) -> bool:
    """Delete an account. Returns False if it did not exist.

    Raises IntegrityError if the account still has transactions — the database
    refuses to orphan them. Callers are expected to handle that.
    """
    account = session.get(Account, account_id)
    if account is None:
        return False

    session.delete(account)
    session.commit()
    return True
