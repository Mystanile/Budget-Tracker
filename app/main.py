from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routers import (
    accounts,
    budgets,
    categories,
    forms,
    goals,
    pages,
    partials,
    reports,
    transactions,
    transfers,
)

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Budget Tracker")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

for module in (
    accounts,
    categories,
    transactions,
    transfers,
    budgets,
    goals,
    reports,
    forms,
    partials,
    pages,
):
    app.include_router(module.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
