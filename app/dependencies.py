"""Shared FastAPI dependencies.

Kept in its own module rather than in app/db.py so the database layer stays
free of web framework imports.
"""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_session

# Used as `session: SessionDep` in route signatures. The older
# `session: Session = Depends(get_session)` form works too, but putting a
# function call in a default argument is a genuine Python trap in general,
# so linters flag it — this form sidesteps that and reads better.
SessionDep = Annotated[Session, Depends(get_session)]
