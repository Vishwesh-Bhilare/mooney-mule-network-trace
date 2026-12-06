"""Investigation cases + reports (PostgreSQL-backed)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.schemas.cases import CaseCreate, CaseUpdate
from backend.app.services import cases as svc

router = APIRouter(prefix="/api/cases", tags=["cases"])


def _guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except SQLAlchemyError:
        raise HTTPException(503, "PostgreSQL unavailable")


@router.post("", status_code=201)
def create(body: CaseCreate, db: Session = Depends(get_db)):
    return _guard(svc.create_case, db, body.analysis_id, body.network_id, body.title, body.notes, body.created_by)


@router.get("")
def list_(status: str | None = None, limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    return _guard(svc.list_cases, db, status, limit)


@router.get("/{case_id}")
def get(case_id: str, db: Session = Depends(get_db)):
    return _guard(svc.get_case, db, case_id)


@router.patch("/{case_id}")
def update(case_id: str, body: CaseUpdate, db: Session = Depends(get_db)):
    return _guard(svc.update_case, db, case_id, body.status, body.notes, body.title)


@router.get("/{case_id}/report")
def report(case_id: str, format: str = Query("json", pattern="^(json|md)$"), db: Session = Depends(get_db)):
    r = _guard(svc.build_report, db, case_id)
    return PlainTextResponse(svc.to_markdown(r), media_type="text/plain; charset=utf-8") if format == "md" else r
