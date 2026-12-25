from uuid import UUID

from fastapi import APIRouter, Response

from contracts import models as m

from .planned import Planned
from .replay import once
from .routes import Key, Session, Version
from .store import Store

router = APIRouter()


@router.get("/bills")
def bills(t: Session) -> m.BillList:
    return Planned(Store(t)).bills()


@router.post("/bills", response_model=m.Bill, status_code=201)
def add_bill(t: Session, key: Key, body: m.BillInput):
    return once(
        t,
        key,
        "bills",
        body,
        lambda: Planned(Store(t)).add_bill(body),
        status_code=201,
    )


@router.put("/bills/{bill_id}")
def edit_bill(
    t: Session, bill_id: UUID, version: Version, body: m.BillInput
) -> m.Bill:
    return Planned(Store(t)).edit_bill(bill_id, version, body)


@router.delete("/bills/{bill_id}", status_code=204)
def delete_bill(t: Session, bill_id: UUID, version: Version):
    Planned(Store(t)).delete_bill(bill_id, version)
    return Response(status_code=204)


@router.post("/bills/{bill_id}/paid", response_model=m.Bill)
def pay_bill(t: Session, key: Key, bill_id: UUID, version: Version, body: m.BillPaid):
    return once(
        t,
        key,
        f"bills/{bill_id}/paid",
        [version, body],
        lambda: Planned(Store(t)).pay_bill(bill_id, version, body),
    )


@router.get("/goals")
def goals(t: Session) -> m.GoalList:
    return Planned(Store(t)).goals()


@router.post("/goals", response_model=m.Goal, status_code=201)
def add_goal(t: Session, key: Key, body: m.GoalInput):
    return once(
        t,
        key,
        "goals",
        body,
        lambda: Planned(Store(t)).add_goal(body),
        status_code=201,
    )


@router.put("/goals/{goal_id}")
def edit_goal(
    t: Session, goal_id: UUID, version: Version, body: m.GoalInput
) -> m.Goal:
    return Planned(Store(t)).edit_goal(goal_id, version, body)


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(t: Session, goal_id: UUID, version: Version):
    Planned(Store(t)).delete_goal(goal_id, version)
    return Response(status_code=204)
