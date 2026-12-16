import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from tests.conftest import MEMBERS, SENT, headers, insert_customer


def staff(user_id, role, manager_id=None, active=True):
    return {"id": str(user_id), "full_name": f"{role} {str(user_id)[:4]}", "role": role,
            "is_active": active, "manager_id": str(manager_id) if manager_id else None}


def add_lead(connection, org, customer, user_id, status="new"):
    lead_id = uuid.uuid4()
    connection.execute(
        text("INSERT INTO leads (id, organization_id, customer_id, title, source_channel_code, status, "
             "interest_summary, assigned_user_id, created_actor_type, created_at, updated_at) "
             "VALUES (:id, :org, :c, 'Lead', 'website', :s, 'x', :u, 'staff', now(), now())"),
        {"id": lead_id, "org": org, "c": customer, "s": status, "u": user_id},
    )
    return lead_id


def add_call(connection, org, customer, lead_id, user_id, temperature, next_call_at=None, ago=0):
    connection.execute(
        text("INSERT INTO call_logs (id, organization_id, lead_id, customer_id, user_id, outcome, temperature, "
             "notes, next_call_at, handed_over, created_at) VALUES (:id, :org, :l, :c, :u, 'answered', :t, '', "
             ":n, false, now() - make_interval(mins => :ago))"),
        {"id": uuid.uuid4(), "org": org, "l": lead_id, "c": customer, "u": user_id, "t": temperature,
         "n": next_call_at, "ago": ago},
    )


def test_manager_sees_own_and_unassigned_executives_with_their_lead_counts(client, monkeypatch):
    from app.db.session import engine
    from app.services import business_client

    org, manager, other_manager = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    mine, unassigned, theirs, inactive = (uuid.uuid4() for _ in range(4))
    MEMBERS[(org, manager)] = "marketing_manager"
    monkeypatch.setattr(business_client, "list_staff", lambda o: [
        staff(manager, "marketing_manager"),
        staff(mine, "marketing_executive", manager),
        staff(unassigned, "marketing_executive"),
        staff(theirs, "marketing_executive", other_manager),
        staff(inactive, "marketing_executive", manager, active=False),
        staff(uuid.uuid4(), "sales_executive", manager),
    ])
    with engine.begin() as connection:
        customer = insert_customer(connection, org)
        hot = add_lead(connection, org, customer, mine)
        add_call(connection, org, customer, hot, mine, "cold", ago=60)
        add_call(connection, org, customer, hot, mine, "hot", datetime.now(UTC) + timedelta(hours=2))
        add_lead(connection, org, customer, mine, "contacted")
        add_lead(connection, org, customer, mine, "converted")

    response = client.get("/api/v1/team/workload?team=marketing", headers=headers(manager, org))

    assert response.status_code == 200
    rows = {row["user_id"]: row for row in response.json()["items"]}
    assert set(rows) == {str(mine), str(unassigned)}
    assert rows[str(mine)] | {"full_name": None} == {
        "user_id": str(mine), "full_name": None, "role": "marketing_executive", "open_leads": 2, "hot": 1,
        "warm": 0, "cold": 0, "callbacks_due": 1, "visits_upcoming": 0, "visits_done": 0, "converted": 1,
    }
    assert rows[str(unassigned)]["open_leads"] == 0


def test_only_that_teams_manager_can_see_it(client, monkeypatch):
    from app.services import business_client

    monkeypatch.setattr(business_client, "list_staff", lambda o: [])
    org = uuid.uuid4()
    for role in ("marketing_executive", "sales_manager"):
        user = uuid.uuid4()
        MEMBERS[(org, user)] = role
        assert client.get("/api/v1/team/workload?team=marketing", headers=headers(user, org)).status_code == 403


def test_manager_assigns_leads_with_a_call_time_and_they_leave_the_waiting_list(client, monkeypatch):
    from app.db.session import engine
    from app.services import business_client

    org, manager, executive, elsewhere = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    MEMBERS[(org, manager)] = "marketing_manager"
    monkeypatch.setattr(business_client, "list_staff", lambda o: [
        staff(executive, "marketing_executive", manager),
        staff(elsewhere, "marketing_executive", uuid.uuid4()),
    ])
    with engine.begin() as connection:
        customer = insert_customer(connection, org)
        lead = add_lead(connection, org, customer, None)
    me = headers(manager, org)
    call_by = (datetime.now(UTC) + timedelta(hours=3)).isoformat()

    refused = client.post("/api/v1/leads/assign", headers=me,
                          json={"team": "marketing", "user_id": str(elsewhere), "lead_ids": [str(lead)]})
    assert refused.status_code == 400 and "another manager" in refused.json()["error"]["message"]

    response = client.post("/api/v1/leads/assign", headers=me, json={
        "team": "marketing", "user_id": str(executive), "lead_ids": [str(lead)], "call_by": call_by})

    assert response.json() == {"assigned": 1}
    assert client.get("/api/v1/leads?unassigned=marketing", headers=me).json()["items"] == []
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT assigned_user_id FROM leads WHERE id = :id"), {"id": lead}) == executive
        assert connection.scalar(text("SELECT assigned_user_id FROM follow_ups WHERE lead_id = :id"), {"id": lead}) == executive
    assert SENT[-1][1:3] == (executive, "task_assigned")


def test_an_executive_cannot_assign_leads(client, monkeypatch):
    org, user = uuid.uuid4(), uuid.uuid4()
    MEMBERS[(org, user)] = "marketing_executive"
    response = client.post("/api/v1/leads/assign", headers=headers(user, org),
                           json={"team": "marketing", "user_id": str(user), "lead_ids": [str(uuid.uuid4())]})
    assert response.status_code == 403


def test_leads_filter_by_several_statuses(client):
    from app.db.session import engine

    org, manager = uuid.uuid4(), uuid.uuid4()
    MEMBERS[(org, manager)] = "marketing_manager"
    with engine.begin() as connection:
        customer = insert_customer(connection, org)
        for status in ("new", "contacted", "lost"):
            add_lead(connection, org, customer, None, status)
    me = headers(manager, org)
    rows = client.get("/api/v1/leads?status=new,contacted", headers=me).json()["items"]
    assert sorted(row["status"] for row in rows) == ["contacted", "new"]
    assert client.get("/api/v1/leads?status=new,bogus", headers=me).status_code in (400, 422)


def test_manager_books_a_call_with_an_instruction(client, monkeypatch):
    from app.db.session import engine
    from app.services import business_client

    org, manager, executive = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    MEMBERS[(org, manager)] = "marketing_manager"
    monkeypatch.setattr(business_client, "list_staff", lambda o: [staff(executive, "marketing_executive", manager)])
    with engine.begin() as connection:
        customer = insert_customer(connection, org)
        lead = add_lead(connection, org, customer, None, "contacted")
        sold = add_lead(connection, org, customer, None, "qualified")
    me = headers(manager, org)
    later = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    body = {"user_id": str(executive), "lead_ids": [str(lead)], "call_at": later, "instruction": " Offer the yearly plan "}

    assert client.post("/api/v1/leads/assign-calls", headers=me, json=body).json() == {"assigned": 1}
    assert client.post("/api/v1/leads/assign-calls", headers=me,
                       json={**body, "lead_ids": [str(sold)]}).status_code == 409
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert client.post("/api/v1/leads/assign-calls", headers=me, json={**body, "call_at": past}).status_code == 400
    with engine.connect() as connection:
        row = connection.execute(text("SELECT assigned_user_id, reason FROM follow_ups WHERE lead_id = :id"),
                                 {"id": lead}).one()
    assert tuple(row) == (executive, "Offer the yearly plan")
