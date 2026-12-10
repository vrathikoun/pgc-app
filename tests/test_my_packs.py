"""Solde des carnets affiché au profil (GET /members/me/packs).
Lancer : python tests/test_my_packs.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "test")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.database import Base  # noqa: E402
import app.models.booking  # noqa: E402,F401  (Member.bookings)
import app.models.course  # noqa: E402,F401  (Booking.course)
from app.models.access_pass import AccessPass  # noqa: E402
from app.routers.members import get_my_packs  # noqa: E402


def test_my_packs():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[AccessPass.__table__])
    db = sessionmaker(bind=engine)()
    now = datetime.now(timezone.utc)
    me = "eleve@example.com"

    def add(email, pass_type, credits, days):
        db.add(AccessPass(email=email, pass_type=pass_type,
                          credits_remaining=credits, expires_at=now + timedelta(days=days)))

    add(me, "pack", 7, 300)
    add(me, "pack", 0, 20)               # épuisé mais valable : affiché à 0
    add(me, "pack", 5, -1)               # expiré : ses cours sont perdus
    add(me, "month_unlimited", None, 30)  # pas un carnet
    add("autre@example.com", "pack", 9, 300)
    db.commit()

    packs = get_my_packs(current=SimpleNamespace(email=me), db=db)
    assert [p.credits_remaining for p in packs] == [0, 7]  # premier à expirer en tête

    assert get_my_packs(current=SimpleNamespace(email="sans@example.com"), db=db) == []


if __name__ == "__main__":
    test_my_packs()
    print("ok")
