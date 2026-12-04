"""Règle d'ouverture des cours d'essai (Google Form).
Lancer : python tests/test_trial.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "test")

from app.routers.trials import is_trial_open  # noqa: E402

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)


def test_is_trial_open():
    later = NOW + timedelta(hours=3)
    # Seuls « Fondamentaux » et « Tous niveaux » sont ouverts, casse ignorée.
    assert is_trial_open("Fondamentaux", later, NOW)
    assert is_trial_open("NoGi tous niveaux", later, NOW)
    assert not is_trial_open("Open Mat", later, NOW)
    assert not is_trial_open("Stage Selma Frontheadlock", later, NOW)
    # Fermeture 2 h avant le cours : 2 h pile passe encore, 1 h 59 non.
    assert is_trial_open("Fondamentaux", NOW + timedelta(hours=2), NOW)
    assert not is_trial_open("Fondamentaux", NOW + timedelta(hours=2) - timedelta(minutes=1), NOW)


if __name__ == "__main__":
    test_is_trial_open()
