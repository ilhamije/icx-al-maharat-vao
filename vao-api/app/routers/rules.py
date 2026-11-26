"""Knowledge and Rules: switch checks on or off and set the severity thresholds (plan v2.1, screen
"Knowledge and Rules"). The audit engine does not exist yet, so a switch is only stored; the response
says so (engine_running = false) and the screen shows it."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import audit, require
from app.findings_logic import (
    DEFAULT_HIGH_MIN,
    DEFAULT_MEDIUM_MIN,
    THRESHOLDS_KEY,
    Thresholds,
    load_thresholds,
)
from app.models import AppSetting, Finding, RuleSetting, User, utcnow
from app.permissions import Capability
from app.rules_catalog import AREAS, CHECK_CODES, CHECKS
from app.schemas import AreaOut, RuleOut, RulesOut, RuleSwitchIn, ThresholdsIn, ThresholdsOut

router = APIRouter(prefix="/rules", tags=["rules"])

ENGINE_RUNNING = False  # set to True in the change that builds the first engine check


async def _build(session: AsyncSession) -> RulesOut:
    th = await load_thresholds(session)
    switches = {r.rule_code: r.enabled for r in (await session.execute(select(RuleSetting))).scalars()}
    counts = dict(
        (
            await session.execute(
                select(Finding.rule_code, func.count()).where(Finding.status == "open").group_by(Finding.rule_code)
            )
        ).all()
    )
    return RulesOut(
        areas=[AreaOut(key=a.key, name_en=a.name_en, name_ar=a.name_ar) for a in AREAS],
        rules=[
            RuleOut(
                code=c.code,
                area=c.area,
                name_en=c.name_en,
                name_ar=c.name_ar,
                enabled=switches.get(c.code, True),
                open_findings=counts.get(c.code, 0),
            )
            for c in CHECKS
        ],
        thresholds=ThresholdsOut(
            high_min=th.high_min,
            medium_min=th.medium_min,
            default_high_min=DEFAULT_HIGH_MIN,
            default_medium_min=DEFAULT_MEDIUM_MIN,
        ),
        engine_running=ENGINE_RUNNING,
    )


@router.get("", response_model=RulesOut)
async def get_rules(
    _: User = Depends(require(Capability.CHANGE_RULES)),
    session: AsyncSession = Depends(get_session),
) -> RulesOut:
    return await _build(session)


@router.patch("/thresholds", response_model=RulesOut)
async def set_thresholds(
    body: ThresholdsIn,
    request: Request,
    user: User = Depends(require(Capability.CHANGE_RULES)),
    session: AsyncSession = Depends(get_session),
) -> RulesOut:
    new = Thresholds(body.high_min, body.medium_min)
    if not new.valid():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "High must be above medium")
    old = await load_thresholds(session)
    row = await session.get(AppSetting, THRESHOLDS_KEY)
    value = {"high_min": new.high_min, "medium_min": new.medium_min}
    if row is None:
        session.add(AppSetting(key=THRESHOLDS_KEY, value=value, updated_by=user.id))
    else:
        row.value = value
        row.updated_by = user.id
        row.updated_at = utcnow()
    audit(
        session,
        "thresholds_changed",
        user=user,
        request=request,
        detail={"from": {"high_min": old.high_min, "medium_min": old.medium_min}, "to": value},
    )
    await session.commit()
    return await _build(session)


@router.patch("/{code}", response_model=RulesOut)
async def switch_rule(
    code: str,
    body: RuleSwitchIn,
    request: Request,
    user: User = Depends(require(Capability.CHANGE_RULES)),
    session: AsyncSession = Depends(get_session),
) -> RulesOut:
    if code not in CHECK_CODES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown rule")
    row = await session.get(RuleSetting, code)
    was = True if row is None else row.enabled
    if row is None:
        session.add(RuleSetting(rule_code=code, enabled=body.enabled, updated_by=user.id))
    else:
        row.enabled = body.enabled
        row.updated_by = user.id
        row.updated_at = utcnow()
    if was != body.enabled:
        audit(
            session,
            "rule_switched",
            user=user,
            request=request,
            detail={"rule": code, "enabled": body.enabled},
        )
    await session.commit()
    return await _build(session)
