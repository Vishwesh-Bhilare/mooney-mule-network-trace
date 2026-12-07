"""Admin login + account/transaction controls + complaint workflow.

Login is optional for the whole app: Overview/Explorer/Account/Workspace
screens work without it. Only the control mutations require an admin
token (see core/security.py); listing control status is public so the UI
can show held/reported badges to everyone. The admin queue, whole-network
hold/release and the draft -> verified -> filed cyber-crime complaint
workflow (services/complaints.py) are admin-only: admins work from the
flagged networks the model detected, not the full transaction graph.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.security import check_credentials, issue_token, require_admin
from backend.app.schemas.admin import (
    ControlRequest, FileComplaintRequest, GenerateComplaintRequest, LoginRequest, VerifyComplaintRequest,
)
from backend.app.services import admin_controls as svc
from backend.app.services import complaints as complaints_svc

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


@router.get("/queue")
def admin_queue(analysis_id: str, min_risk: float = Query(50.0, ge=0, le=100),
                actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    """Admin-only queue: flagged (likely mule) networks only — never the full graph."""
    return _guard(complaints_svc.list_admin_queue, db, analysis_id, min_risk)


@router.post("/networks/{network_id}/hold")
def hold_network(network_id: str, body: ControlRequest,
                 actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    """Stop a whole flagged network (TRACE-internal held flag on every member)."""
    return _guard(svc.hold_network, db, body.analysis_id, network_id, actor, body.reason)


@router.post("/networks/{network_id}/release")
def release_network(network_id: str, body: ControlRequest,
                    actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(svc.release_network, db, body.analysis_id, network_id, actor, body.reason)


@router.post("/networks/{network_id}/attention-report", status_code=201)
def generate_attention_report(network_id: str, body: GenerateComplaintRequest,
                              actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    """Generate a draft cyber-crime complaint for one flagged network, based on
    the model prediction via a self-attention transformer over its accounts."""
    return _guard(complaints_svc.generate_complaint, db, body.analysis_id, network_id, actor)


@router.get("/networks/{network_id}/complaint")
def latest_complaint(network_id: str, analysis_id: str,
                     actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(complaints_svc.latest_complaint, db, analysis_id, network_id)


@router.get("/complaints")
def list_complaints(analysis_id: str | None = None, status: str | None = None,
                    actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(complaints_svc.list_complaints, db, analysis_id, status)


@router.get("/complaints/{complaint_id}")
def get_complaint(complaint_id: str,
                  actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(complaints_svc.get_complaint, db, complaint_id)


@router.post("/complaints/{complaint_id}/verify")
def verify_complaint(complaint_id: str, body: VerifyComplaintRequest,
                     actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    """Admin cross-verification: verified requires the full checklist; rejected needs a note."""
    return _guard(complaints_svc.verify_complaint, db, complaint_id, actor,
                  body.decision, body.notes, body.checklist)


@router.post("/complaints/{complaint_id}/file")
def file_complaint(complaint_id: str, body: FileComplaintRequest,
                   actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    """File a verified complaint to Cyber Crime (records the reference and marks
    the network's accounts complaint_filed in TRACE)."""
    return _guard(complaints_svc.file_complaint, db, complaint_id, actor,
                  body.external_reference, body.notes)


@router.get("/complaints/{complaint_id}/report")
def complaint_report(complaint_id: str, format: str = Query("json", pattern="^(json|md)$"),
                     actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    c = _guard(complaints_svc.get_complaint, db, complaint_id)
    if format == "md":
        return PlainTextResponse(c["report_markdown"] or "", media_type="text/plain; charset=utf-8")
    return c


@router.post("/transactions/{transaction_id}/hold")
def hold_transaction(transaction_id: str, body: ControlRequest,
                     actor: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _guard(svc.hold_transaction, db, body.analysis_id, transaction_id,
                  actor, body.reason)
