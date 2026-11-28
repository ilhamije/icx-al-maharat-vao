"""Review Queue: the reviewer decides findings and handles proposed fixes."""

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import audit, require
from app.findings_logic import load_thresholds
from app.models import Finding, Proposal, ReviewDecision, User, utcnow
from app.permissions import Capability
from app.routers.findings import SortKey, finding_detail, list_findings, proposal_out
from app.schemas import (
    DecisionIn,
    FindingDetailOut,
    FindingListOut,
    ProposalDecisionIn,
    ProposalEditIn,
    ProposalOut,
)
from sqlalchemy import select

router = APIRouter(prefix="/review", tags=["review"])


@router.get("/findings", response_model=FindingListOut)
async def queue(
    q: str | None = Query(None, max_length=200),
    rule: str | None = Query(None, max_length=64),
    sort: SortKey = "score_desc",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(require(Capability.DECIDE_FINDINGS)),
    session: AsyncSession = Depends(get_session),
) -> FindingListOut:
    """Medium and high findings that nobody has decided yet, highest risk first. Low findings are
    only logged (plan: weekly digest), so they are not in the queue."""
    th = await load_thresholds(session)
    return await list_findings(
        session, user, severity=None, state="open", min_score=th.medium_min, limit=limit, offset=offset,
        search=q, rule=rule, sort=sort,
    )


@router.post("/findings/{finding_id}/decision", response_model=FindingDetailOut)
async def decide(
    finding_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    user: User = Depends(require(Capability.DECIDE_FINDINGS)),
    session: AsyncSession = Depends(get_session),
) -> FindingDetailOut:
    f = await session.get(Finding, finding_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
    if f.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "Already decided")
    now = utcnow()
    f.status = "resolved"
    f.decision = body.decision
    f.decided_by = user.id
    f.decided_at = now
    session.add(
        ReviewDecision(finding_id=f.id, user_id=user.id, decision=body.decision, comment=body.comment, decided_at=now)
    )
    auto_rejected = 0
    if body.decision == "valid":
        # A false alarm needs no correction: its open proposals are closed with that reason.
        drafts = (
            await session.execute(select(Proposal).where(Proposal.finding_id == f.id, Proposal.state == "draft"))
        ).scalars()
        for p in drafts:
            p.state = "rejected"
            p.decided_by = user.id
            p.decided_at = now
            p.decision_comment = "Finding decided valid"
            auto_rejected += 1
    audit(
        session,
        "finding_decided",
        user=user,
        request=request,
        detail={"finding": str(f.id), "decision": body.decision, "proposals_closed": auto_rejected},
    )
    await session.commit()
    return await finding_detail(session, f, user)


async def _draft(session: AsyncSession, proposal_id: uuid.UUID) -> Proposal:
    p = await session.get(Proposal, proposal_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Proposal not found")
    if p.state != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "Proposal is already closed")
    return p


@router.patch("/proposals/{proposal_id}", response_model=ProposalOut)
async def edit_proposal(
    proposal_id: uuid.UUID,
    body: ProposalEditIn,
    request: Request,
    user: User = Depends(require(Capability.APPROVE_PROPOSALS)),
    session: AsyncSession = Depends(get_session),
) -> ProposalOut:
    p = await _draft(session, proposal_id)
    if body.summary is not None:
        p.summary = body.summary
    if body.lines is not None:
        p.lines = [ln.model_dump() for ln in body.lines]
    p.edited_by = user.id
    audit(session, "proposal_edited", user=user, request=request, detail={"proposal": str(p.id)})
    await session.commit()
    return proposal_out(p)


def _balanced(p: Proposal) -> bool:
    lines = p.lines or []
    if not lines:
        return True  # advice only, no entry
    debit = sum((Decimal(ln["debit"]) for ln in lines), Decimal(0))
    credit = sum((Decimal(ln["credit"]) for ln in lines), Decimal(0))
    return debit == credit and debit > 0


@router.post("/proposals/{proposal_id}/approve", response_model=ProposalOut)
async def approve_proposal(
    proposal_id: uuid.UUID,
    body: ProposalDecisionIn,
    request: Request,
    user: User = Depends(require(Capability.APPROVE_PROPOSALS)),
    session: AsyncSession = Depends(get_session),
) -> ProposalOut:
    p = await _draft(session, proposal_id)
    if not _balanced(p):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Debits and credits must be equal")
    p.state = "approved"
    p.decided_by = user.id
    p.decided_at = utcnow()
    p.decision_comment = body.comment
    audit(session, "proposal_approved", user=user, request=request, detail={"proposal": str(p.id)})
    await session.commit()
    return proposal_out(p)


@router.post("/proposals/{proposal_id}/reject", response_model=ProposalOut)
async def reject_proposal(
    proposal_id: uuid.UUID,
    body: ProposalDecisionIn,
    request: Request,
    user: User = Depends(require(Capability.APPROVE_PROPOSALS)),
    session: AsyncSession = Depends(get_session),
) -> ProposalOut:
    p = await _draft(session, proposal_id)
    p.state = "rejected"
    p.decided_by = user.id
    p.decided_at = utcnow()
    p.decision_comment = body.comment
    audit(session, "proposal_rejected", user=user, request=request, detail={"proposal": str(p.id)})
    await session.commit()
    return proposal_out(p)
