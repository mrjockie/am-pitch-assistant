"""Admin command line.

  python -m app.cli bootstrap            # create the first admin from BOOTSTRAP_ADMIN_* env vars (idempotent)
  python -m app.cli seed [--inline]      # demo users, glossary, and the 5 dummy toolkits
  python -m app.cli create-user EMAIL NAME ROLE PASSWORD
  python -m app.cli import-glossary      # starter bilingual glossary only (production: no demo users/data)
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import func, select

from app.config import REPO_ROOT, get_settings
from app.db import SessionLocal
from app.models import DeckTemplate, GlossaryTerm, Role, Toolkit, User
from app.security import hash_password
from app.worker import registry  # noqa: F401
from app.worker.queue import run_pending

SEED_DIR = REPO_ROOT / "seed"

DEMO_USERS = [
    ("am@example.com", "Andi Pratama (AM)", Role.am, "am123456"),
    ("am2@example.com", "Budi Santoso (AM)", Role.am, "am234567"),
    ("manager@example.com", "Sari Wulandari (Manager)", Role.manager, "manager123"),
]

SEED_TOOLKITS = [
    # file, product name, owner, valid_until offset (days) or None
    ("TelcoScore_Sales_Toolkit_v2.1.pdf", "TelcoScore", "Product - Credit Scoring", 365),
    ("TelcoScore_Commercial_Model.xlsx", "TelcoScore Commercial Model", "Product - Credit Scoring", 365),
    ("LokaSight_Sales_Toolkit_2026.pptx", "LokaSight", "Product - Location Insight", 365),
    ("VeriFi_Identity_Toolkit.docx", "VeriFi Identity", "Product - Identity & Fraud", None),
    ("SMSBank_Connect_Toolkit_2026.pdf", "SMSBank Connect", "Product - DFS", 180),
]


def _upsert_user(db, email: str, name: str, role: Role, password: str) -> bool:
    if db.scalar(select(User).where(func.lower(User.email) == email.lower())):
        return False
    db.add(User(email=email.lower(), name=name, role=role, password_hash=hash_password(password)))
    return True


def bootstrap() -> None:
    s = get_settings()
    with SessionLocal() as db:
        created = _upsert_user(db, s.bootstrap_admin_email, "Administrator", Role.admin, s.bootstrap_admin_password)
        db.commit()
    print(f"Admin {s.bootstrap_admin_email}: {'created' if created else 'already exists'}")


def import_seed_glossary(db) -> int:
    """Add seed/glossary.csv terms that do not exist yet. Returns the number added."""
    n = 0
    with open(SEED_DIR / "glossary.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not db.scalar(select(GlossaryTerm).where(func.lower(GlossaryTerm.term_en) == row["term_en"].lower())):
                db.add(GlossaryTerm(term_en=row["term_en"], term_id=row["term_id"] or row["term_en"],
                                    keep_as_is=row["keep_as_is"].lower() == "yes", notes=row.get("notes") or None))
                n += 1
    db.commit()
    return n


def seed(inline: bool) -> None:
    from app.services.ingest.pipeline import create_upload

    bootstrap()
    with SessionLocal() as db:
        for email, name, role, pw in DEMO_USERS:
            if _upsert_user(db, email, name, role, pw):
                print(f"User {email} ({role.value}) created, password: {pw}")
        db.commit()

        n = import_seed_glossary(db)
        print(f"Glossary: {n} terms added")

        admin = db.scalar(select(User).where(User.role == Role.admin).order_by(User.created_at))
        for filename, product, owner, days in SEED_TOOLKITS:
            if db.scalar(select(Toolkit).where(Toolkit.product_name == product)):
                print(f"Toolkit {product}: already exists, skipped")
                continue
            data = (SEED_DIR / "toolkits" / filename).read_bytes()
            create_upload(
                db, filename=filename, data=data, uploaded_by=admin.id if admin else None, product_name=product,
                owner=owner, valid_until=date.today() + timedelta(days=days) if days else None,
            )
            print(f"Toolkit {product}: uploaded, ingestion queued")

        if not db.scalar(select(DeckTemplate.id).limit(1)):
            from app.api.templates import inspect_layouts
            from app.services import storage
            from app.services.pitch.render import neutral_template_bytes

            data = neutral_template_bytes()
            key = storage.put_bytes("templates/demo/Demo_Master_Template.pptx", data)
            db.add(DeckTemplate(name="Demo master template (neutral, replace with the official one)", file_path=key,
                                layouts=inspect_layouts(data), is_default=True, uploaded_by=admin.id if admin else None))
            db.commit()
            print("Deck template: neutral demo master added as default")

        seed_radar(db)
        seed_history(db)

    if inline:
        from app.services.radar.run import enqueue_due_searches

        with SessionLocal() as db:
            enqueue_due_searches(db)
        n = run_pending()
        print(f"Processed {n} job(s) inline")
    else:
        print("Ingestion jobs are queued; the worker will process them.")


DEMO_RADAR = [
    dict(name="Discover: fraud & identity in finance", mode="discovery", keywords="fraud identity verification",
         industry=None, signal_types=[], schedule="weekly", alert_min_score=60),
    dict(name="Discover: SMS banking & OTP tenders", mode="discovery", keywords="sms otp notification",
         industry="Banking", signal_types=["tender"], schedule="daily", alert_min_score=60),
]


def seed_radar(db) -> None:
    """Two saved demo searches for the demo AM, due now: the worker's scheduler runs them (fictional signals)."""
    from datetime import datetime, timezone

    from app.models import RadarSearch

    am = db.scalar(select(User).where(User.email == DEMO_USERS[0][0]))
    if am is None or db.scalar(select(RadarSearch.id).where(RadarSearch.owner_id == am.id).limit(1)):
        return
    for spec in DEMO_RADAR:
        db.add(RadarSearch(owner_id=am.id, next_run_at=datetime.now(timezone.utc), **spec))
    db.commit()
    print(f"Radar: {len(DEMO_RADAR)} demo searches added for {am.email} (run by the worker's scheduler)")


# Fictional closed and open deals so the Phase 5 dashboard has something to show. (client, industry, persona,
# owner index, days ago, problems as (statement, product or None), outcome, reason, value in IDR million)
DEMO_HISTORY = [
    ("PT Arta Kredit Mandiri", "Multifinance", "Chief Risk Officer", 0, 110,
     [("New-to-credit applicants have no bureau history", "TelcoScore"), ("Fraud in digital onboarding", "VeriFi Identity")],
     "won", "product_fit", 2800),
    ("PT Dana Cepat Indonesia", "Fintech", "Head of Risk", 0, 95,
     [("Account takeover through SIM swap", "VeriFi Identity")], "won", "data_privacy", 1200),
    ("PT Bank Pesisir Timur", "Banking", "Head of Digital Banking", 1, 90,
     [("OTP messages arrive late", "SMSBank Connect"), ("Branch network planning outside Java", "LokaSight")],
     "lost", "price", 1900),
    ("PT Pembiayaan Rakyat Sejahtera", "Multifinance", "CFO", 1, 80,
     [("Rising NPF in cash loans", "TelcoScore"), ("Collections cannot reach customers", None)],
     "lost", "integration_effort", 2100),
    ("PT Toko Rumah Nusantara", "Retail", "Head of Expansion", 0, 70,
     [("Choosing sites for 150 new stores", "LokaSight")], "won", "relationship", 900),
    ("PT Asuransi Lindung Jaya", "Insurance", "Chief Operating Officer", 1, 60,
     [("Claim fraud in the digital channel", "VeriFi Identity"), ("Policy-holder reminders fail", "SMSBank Connect")],
     "no_decision", "timing_budget", 1500),
    ("PT Kredit Motor Andalan", "Multifinance", "Chief Risk Officer", 1, 45,
     [("Scoring thin-file motorcycle buyers", "TelcoScore")], "lost", "price", 1600),
    ("PT Logistik Sinar Timur", "Logistics", "Head of Network Planning", 0, 30,
     [("Hub locations in Sulawesi", "LokaSight"), ("Driver identity checks", "VeriFi Identity")], "pitched", None, 1100),
    ("PT Bank Digital Harapan", "Banking", "Chief Digital Officer", 0, 14,
     [("Onboarding drop-off from slow verification", "VeriFi Identity"), ("Core ledger replacement", None)],
     "open", None, None),
]


def seed_history(db) -> None:
    """Demo history for the manager dashboard: closed deals, ratings and usage over ~4 months. Idempotent."""
    from datetime import datetime, timezone

    from app.models import OutputFeedback, PitchProject, ProblemStatement, SolutionMapping, UsageEvent
    from app.services.learning import prompt_versions
    from app.services.projects.workflow import normalize_client_name

    marker = "[Demo history]"
    if db.scalar(select(PitchProject.id).where(PitchProject.meeting_notes.startswith(marker)).limit(1)):
        return
    owners = [db.scalar(select(User).where(User.email == e)) for e, _name, role, _pw in DEMO_USERS if role == Role.am]
    toolkits = {t.product_name: t.id for t in db.scalars(select(Toolkit))}
    if not all(owners) or not toolkits:
        return
    now = datetime.now(timezone.utc)
    for client, industry, persona, oi, ago, problems, outcome, reason, value in DEMO_HISTORY:
        created = now - timedelta(days=ago)
        p = PitchProject(owner_id=owners[oi].id, client_name=client, client_name_norm=normalize_client_name(client),
                         industry=industry, persona=persona, meeting_notes=f"{marker} Fictional deal for the dashboard demo.",
                         output_language="id", pitch_length=30, status="confirmed", created_at=created, updated_at=created,
                         research={"researched_at": created.isoformat(), "demo": True,
                                   "prompt_versions": prompt_versions(["client_research", "problem_statements", "solution_mapping"])},
                         confirmed_at=created + timedelta(days=2))
        db.add(p)
        db.flush()
        names = []
        for rank, (statement, product) in enumerate(problems):
            prob = ProblemStatement(project_id=p.id, statement=statement, category="client_specific", confidence="medium",
                                    origin="am", decision="relevant", rank=rank, evidence="Demo history",
                                    mapping_status="done", gap_note=None if product else "No matching product (demo)")
            db.add(prob)
            db.flush()
            if product and product in toolkits:
                db.add(SolutionMapping(problem_id=prob.id, toolkit_id=toolkits[product], product_name=product,
                                       fit="strong", citations=[], origin="am", selected=True))
                names.append(product)
        if outcome != "open":
            p.outcome, p.pitched_at = outcome, (created + timedelta(days=7)).date()
            p.deal_value_idr = value * 1_000_000 if value else None
        if outcome in ("won", "lost", "no_decision"):
            p.outcome_reason, p.outcome_at, p.outcome_products = reason, created + timedelta(days=30), names
        elif value:
            p.deal_value_idr = value * 1_000_000
        uid = owners[oi].id
        for i, ev in enumerate(["project_created", "research_started", "project_confirmed", "pitch_generated", "pitch_downloaded"]):
            db.add(UsageEvent(user_id=uid, event=ev, project_id=p.id, meta={}, created_at=created + timedelta(days=i)))
        db.add(OutputFeedback(project_id=p.id, target="deck", rating=1 if outcome == "won" else -1, user_id=uid,
                              comment=None if outcome == "won" else "Too many slides for a 30-minute meeting",
                              prompt_versions={"deck_content": "1.0.0"}, created_at=created + timedelta(days=4)))
    for week in range(8):
        for oi, owner in enumerate(owners):
            for k in range(2 + (week + oi) % 3):
                db.add(UsageEvent(user_id=owner.id, event="kb_question", meta={"answered": True},
                                  created_at=now - timedelta(days=7 * week + k)))
    db.commit()
    print(f"History: {len(DEMO_HISTORY)} fictional demo deals added for the dashboard")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap")
    sp = sub.add_parser("seed")
    sp.add_argument("--inline", action="store_true", help="process ingestion now instead of waiting for the worker")
    cu = sub.add_parser("create-user")
    cu.add_argument("email")
    cu.add_argument("name")
    cu.add_argument("role", choices=[r.value for r in Role])
    cu.add_argument("password")
    sub.add_parser("import-glossary")
    a = p.parse_args(argv)
    if a.cmd == "bootstrap":
        bootstrap()
    elif a.cmd == "seed":
        seed(a.inline)
    elif a.cmd == "import-glossary":
        with SessionLocal() as db:
            print(f"Glossary: {import_seed_glossary(db)} terms added")
    elif a.cmd == "create-user":
        with SessionLocal() as db:
            ok = _upsert_user(db, a.email, a.name, Role(a.role), a.password)
            db.commit()
        print("created" if ok else "already exists")
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
