# Local dev only: two example companies with staff, reporting lines and channels. Safe to run again.
# Kept out of the service image on purpose, because the password is public.
# Run: docker compose exec -T auth-service python - < scripts/seed-demo-data.py
import secrets

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Membership, Organization, OrganizationChannel, Role, User

PASSWORD = "password123"
SHARED = ("nimal.fernando@crmai.example", "Nimal Fernando")  # works for both companies

# Each person is (email, name, role, manager email, active). A manager must come before their team.
COMPANIES = [
    {
        "name": "Serendib Holidays",
        "industry": "Travel and tourism",
        "product_label": "package",
        "channels": {"website": True, "email": True},
        "staff": [
            ("amaya.perera@serendib.example", "Amaya Perera", "admin", None, True),
            ("kasun.silva@serendib.example", "Kasun Silva", "marketing_manager", None, True),
            ("tharushi.jayasinghe@serendib.example", "Tharushi Jayasinghe", "sales_manager", None, True),
            ("dilan.wickramasinghe@serendib.example", "Dilan Wickramasinghe", "marketing_executive", "kasun.silva@serendib.example", True),
            ("sachini.gunawardena@serendib.example", "Sachini Gunawardena", "marketing_executive", "kasun.silva@serendib.example", True),
            ("ruwan.bandara@serendib.example", "Ruwan Bandara", "sales_executive", "tharushi.jayasinghe@serendib.example", True),
            ("ishara.dissanayake@serendib.example", "Ishara Dissanayake", "sales_executive", "tharushi.jayasinghe@serendib.example", True),
            ("malith.rajapaksha@serendib.example", "Malith Rajapaksha", "sales_executive", "tharushi.jayasinghe@serendib.example", False),
            (*SHARED, "sales_executive", "tharushi.jayasinghe@serendib.example", True),
        ],
    },
    {
        "name": "Lanka Learn Academy",
        "industry": "Education",
        "product_label": "course",
        "channels": {"website": True, "email": False},
        "staff": [
            ("hiruni.senanayake@lankalearn.example", "Hiruni Senanayake", "admin", None, True),
            (*SHARED, "marketing_manager", None, True),
            ("chamodi.herath@lankalearn.example", "Chamodi Herath", "marketing_executive", SHARED[0], True),
            ("pasindu.kumara@lankalearn.example", "Pasindu Kumara", "sales_manager", None, True),
            ("nadeesha.ranasinghe@lankalearn.example", "Nadeesha Ranasinghe", "sales_executive", "pasindu.kumara@lankalearn.example", True),
        ],
    },
]

with SessionLocal() as db:
    roles = {role.name: role for role in db.scalars(select(Role))}
    password_hash = hash_password(PASSWORD)
    for company in COMPANIES:
        org = db.scalar(select(Organization).where(Organization.name == company["name"]))
        if org is not None:
            print(f"exists   {company['name']}")  # never overwrite changes made while demoing
            continue
        org = Organization(
            name=company["name"], industry=company["industry"], product_label=company["product_label"],
            widget_key=f"wk_{secrets.token_urlsafe(24)}",
        )
        org.channel_settings = [OrganizationChannel(code=c, is_enabled=on) for c, on in company["channels"].items()]
        db.add(org)
        people = {}
        for email, full_name, role_name, manager_email, active in company["staff"]:
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, password_hash=password_hash, full_name=full_name, role=roles[role_name])
                db.add(user)
            db.flush()
            people[email] = user
            manager = people.get(manager_email)
            db.add(Membership(
                user=user, organization=org, role=roles[role_name], is_active=active,
                manager_id=manager.id if manager else None,
            ))
        db.commit()
        print(f"created  {company['name']} with {len(company['staff'])} staff")
