"""Admin login + account/transaction controls.

Login is optional for the whole app: Overview/Explorer/Account/Workspace
screens work without it. Only the control mutations require an admin
token (see core/security.py); listing control status is public so the UI
can show held/reported badges to everyone.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.security import check_credentials, issue_token, require_admin
from backend.app.schemas.admin import ControlRequest, LoginRequest
from backend.app.services import admin_controls as svc

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except SQLAlchemyError:
        raise HTTPException(503, "PostgreSQL unavailable")


@router.post("/login")
def login(body: LoginRequest):
    if not check_credentials(body.username, body.password):
        raise HTTPException(401, "invalid username or password")
    return {"access_token": issue_token(body.username), "token_type": "bearer",
            "username": body.username, "admin": True}


@router.get("/me")
def me(actor: str = Depends(require_admin)):
    return {"username": actor, "admin": True}


@router.get("/controls")
def controls(analysis_id: str, db: Session = Depends(get_db)):
    return _guard(svc.list_controls, db, analysis_id)


@router.post("/accounts/{account_id}/hold")
def hold_account(account_id: str, body: ControlRequest,
                 actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(svc.hold_account, db, body.analysis_id, account_id, actor, body.reason)


@router.post("/accounts/{account_id}/release")
def release_account(account_id: str, body: ControlRequest,
                    actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(svc.release_account, db, body.analysis_id, account_id, actor, body.reason)


@router.post("/accounts/{account_id}/report-risk")
def report_risk(account_id: str, body: ControlRequest,
                actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(svc.report_risk, db, body.analysis_id, account_id, actor, body.reason)


@router.post("/transactions/{transaction_id}/hold")
def hold_transaction(transaction_id: str, body: ControlRequest,
                     actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(svc.hold_transaction, db, body.analysis_id, transaction_id,
                  actor, body.reason)
