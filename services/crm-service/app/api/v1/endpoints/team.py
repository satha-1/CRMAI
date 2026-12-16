from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Member, get_db, get_member
from app.core.errors import AppError
from app.models import CallLog, Lead, SiteVisit
from app.services import business_client

router = APIRouter(prefix="/team", tags=["team"])

MANAGER = {"marketing": "marketing_manager", "sales": "sales_manager"}
EXECUTIVE = {"marketing": "marketing_executive", "sales": "sales_executive"}
OPEN = {"marketing": {"new", "contacted"}, "sales": {"qualified"}}
UPCOMING_VISIT = {"scheduled", "on_the_way", "checked_in"}


@router.get("/workload")
def workload(
    team: Literal["marketing", "sales"] = "marketing",
    member: Member = Depends(get_member),
    db: Session = Depends(get_db),
):
    """Each executive in the manager's team with their open leads, so the manager can share out work."""
    if member.role != MANAGER[team]:
        raise AppError(403, "FORBIDDEN", f"Only the {team} manager can see this team")
    org = member.organization_id
    # An executive with no manager yet shows for every manager of the team, as in the assign pages.
    execs = [
        s for s in business_client.list_staff(org)
        if s["role"] == EXECUTIVE[team] and s["is_active"] and s["manager_id"] in (None, str(member.user_id))
    ]
    ids = [s["id"] for s in execs]

    # The latest call on each lead gives its temperature and when to call back.
    latest = (
        select(CallLog.lead_id, CallLog.temperature, CallLog.next_call_at)
        .where(CallLog.organization_id == org)
        .distinct(CallLog.lead_id)
        .order_by(CallLog.lead_id, CallLog.created_at.desc())
        .subquery()
    )
    leads = db.execute(
        select(Lead.assigned_user_id, Lead.status, latest.c.temperature, latest.c.next_call_at)
        .outerjoin(latest, latest.c.lead_id == Lead.id)
        .where(Lead.organization_id == org, Lead.assigned_user_id.in_(ids))
    ).all()
    visits = db.execute(
        select(SiteVisit.user_id, SiteVisit.status).where(SiteVisit.organization_id == org, SiteVisit.user_id.in_(ids))
    ).all()

    soon = datetime.now(UTC) + timedelta(hours=24)
    items = []
    for s in execs:
        mine = [row for row in leads if str(row.assigned_user_id) == s["id"]]
        open_ = [row for row in mine if row.status in OPEN[team]]
        own_visits = [v.status for v in visits if str(v.user_id) == s["id"]]
        items.append({
            "user_id": s["id"], "full_name": s["full_name"], "role": s["role"],
            "open_leads": len(open_),
            "hot": sum(row.temperature == "hot" for row in open_),
            "warm": sum(row.temperature == "warm" for row in open_),
            "cold": sum(row.temperature == "cold" for row in open_),
            "callbacks_due": sum(row.next_call_at is not None and row.next_call_at <= soon for row in open_),
            "visits_upcoming": sum(v in UPCOMING_VISIT for v in own_visits),
            "visits_done": sum(v == "completed" for v in own_visits),
            "converted": sum(row.status == "converted" for row in mine),
        })
    return {"items": items, "next_cursor": None}
