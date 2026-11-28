"""Alerts Centre and the shared finding views. Everyone who may see findings can list, open and
acknowledge them. Deciding is in review.py."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import audit, require
from app.findings_logic import DEFAULT_THRESHOLDS, Thresholds, load_thresholds, score_range, severity_of
from app.models import Finding, FindingAck, Proposal, ReviewDecision, User, as_utc
from app.permissions import Capability
from app.schemas import (
    EvidenceItem,
    FindingDetailOut,
    FindingListOut,
    FindingOut,
    ProposalLine,
    ProposalOut,
    SeverityCounts,
)

router = APIRouter(prefix="/findings", tags=["findings"])

SeverityFilter = Literal["high", "medium", "low"]


async def ack_info(
    session: AsyncSession, ids: list[uuid.UUID], user_id: uuid.UUID
) -> tuple[dict[uuid.UUID, int], set[uuid.UUID]]:
    if not ids:
        return {}, set()
    rows = (
        await session.execute(
            select(FindingAck.finding_id, func.count()).where(FindingAck.finding_id.in_(ids)).group_by(
                FindingAck.finding_id
            )
        )
    ).all()
    mine = (
        await session.execute(
            select(FindingAck.finding_id).where(FindingAck.finding_id.in_(ids), FindingAck.user_id == user_id)
        )
    ).scalars()
    return {fid: n for fid, n in rows}, set(mine)


def finding_out(
    f: Finding, counts: dict[uuid.UUID, int], mine: set[uuid.UUID], th: Thresholds = DEFAULT_THRESHOLDS
) -> FindingOut:
    return FindingOut(
        id=f.id,
        created_at=as_utc(f.created_at),
        source=f.source,
        rule_code=f.rule_code,
        layer=f.layer,
        score=f.score,
        severity=severity_of(f.score, th),
        reference=f.reference,
        title_en=f.title_en,
        title_ar=f.title_ar,
        status=f.status,
        decision=f.decision,
        decided_at=as_utc(f.decided_at),
        ack_count=counts.get(f.id, 0),
        acked_by_me=f.id in mine,
    )


async def open_counts(session: AsyncSession, th: Thresholds) -> SeverityCounts:
    out = {}
    for sev in ("high", "medium", "low"):
        lo, hi = score_range(sev, th)
        out[sev] = (
            await session.execute(
                select(func.count())
                .select_from(Finding)
                .where(Finding.status == "open", Finding.score >= lo, Finding.score <= hi)
            )
        ).scalar_one()
    return SeverityCounts(**out)


async def list_findings(
    session: AsyncSession,
    user: User,
    *,
    severity: str | None,
    state: str,
    min_score: int | None,
    limit: int,
    offset: int,
) -> FindingListOut:
    th = await load_thresholds(session)
    q = select(Finding)
    if severity:
        lo, hi = score_range(severity, th)  # type: ignore[arg-type]
        q = q.where(Finding.score >= lo, Finding.score <= hi)
    if min_score is not None:
        q = q.where(Finding.score >= min_score)
    if state != "all":
        q = q.where(Finding.status == state)
    total = (await session.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (
        (await session.execute(q.order_by(Finding.score.desc(), Finding.created_at.desc()).limit(limit).offset(offset)))
        .scalars()
        .all()
    )
    counts, mine = await ack_info(session, [f.id for f in rows], user.id)
    return FindingListOut(
        items=[finding_out(f, counts, mine, th) for f in rows],
        total=total,
        open_counts=await open_counts(session, th),
    )


@router.get("", response_model=FindingListOut)
async def alerts_list(
    severity: SeverityFilter | None = None,
    state: Literal["open", "resolved", "all"] = "open",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(require(Capability.VIEW_FINDINGS)),
    session: AsyncSession = Depends(get_session),
) -> FindingListOut:
    return await list_findings(
        session, user, severity=severity, state=state, min_score=None, limit=limit, offset=offset
    )


def proposal_out(p: Proposal) -> ProposalOut:
    return ProposalOut(
        id=p.id,
        summary=p.summary,
        lines=[ProposalLine(**ln) for ln in (p.lines or [])],
        state=p.state,
        decided_at=as_utc(p.decided_at),
        decision_comment=p.decision_comment,
    )


async def finding_detail(session: AsyncSession, f: Finding, user: User) -> FindingDetailOut:
    counts, mine = await ack_info(session, [f.id], user.id)
    proposals = (
        (await session.execute(select(Proposal).where(Proposal.finding_id == f.id).order_by(Proposal.created_at)))
        .scalars()
        .all()
    )
    decided_by_name = None
    comment = None
    if f.decided_by:
        who = await session.get(User, f.decided_by)
        decided_by_name = who.full_name if who else None
        last = (
            await session.execute(
                select(ReviewDecision).where(ReviewDecision.finding_id == f.id).order_by(ReviewDecision.id.desc())
            )
        ).scalars().first()
        comment = last.comment if last else None
    base = finding_out(f, counts, mine, await load_thresholds(session))
    return FindingDetailOut(
        **base.model_dump(),
        explanation_en=f.explanation_en,
        explanation_ar=f.explanation_ar,
        evidence=[EvidenceItem(**e) for e in (f.evidence or [])],
        decided_by_name=decided_by_name,
        decision_comment=comment,
        proposals=[proposal_out(p) for p in proposals],
    )


@router.get("/{finding_id}", response_model=FindingDetailOut)
async def get_finding(
    finding_id: uuid.UUID,
    user: User = Depends(require(Capability.VIEW_FINDINGS)),
    session: AsyncSession = Depends(get_session),
) -> FindingDetailOut:
    f = await session.get(Finding, finding_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
    return await finding_detail(session, f, user)


@router.post("/{finding_id}/ack", response_model=FindingDetailOut)
async def acknowledge(
    finding_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Capability.VIEW_FINDINGS)),
    session: AsyncSession = Depends(get_session),
) -> FindingDetailOut:
    """"I have seen this." Per person, idempotent. It does not change the finding's status."""
    f = await session.get(Finding, finding_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
    user_id = user.id
    session.add(FindingAck(finding_id=finding_id, user_id=user_id))
    try:
        await session.flush()
        audit(session, "finding_acknowledged", user=user, request=request, detail={"finding": str(finding_id)})
        await session.commit()
    except IntegrityError:
        await session.rollback()  # already acknowledged by this person
    # reload: a rollback expires every loaded object, the user included
    f = await session.get(Finding, finding_id)
    user = await session.get(User, user_id)
    return await finding_detail(session, f, user)
