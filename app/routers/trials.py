"""Cours d'essai réservés depuis le Google Form du club, sans compte.

Le script Apps Script du formulaire (scripts/trial_form.gs) :
- rafraîchit chaque heure la liste des créneaux via `GET /trials/courses` ;
- transmet chaque réponse à `POST /trials`.
Les deux exigent l'en-tête X-Cron-Secret (même secret que les tâches planifiées).

Règles du club : un seul essai par email ; seuls les cours « Fondamentaux » et
« Tous niveaux » sont ouverts, jusqu'à 2 h avant le début. L'essai prend une
place sur la jauge du cours et se paie à l'accueil.
"""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import guest_qr_url
from app.core.timezone import as_paris, as_utc, now_utc
from app.database import get_db
from app.models.access_pass import TRIAL_PASS, AccessPass
from app.models.course import Course
from app.routers.tasks import _require_cron_secret
from app.services import email_service, waitlist_service

router = APIRouter(
    prefix="/trials", tags=["Trials"], dependencies=[Depends(_require_cron_secret)]
)

TRIAL_COURSE_KEYWORDS = ("fondamentaux", "tous niveaux")
TRIAL_CUTOFF = timedelta(hours=2)
TRIAL_HORIZON = timedelta(days=14)
_JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]


def is_trial_open(course_name: str, start: datetime, now: datetime) -> bool:
    """Cours ouvert à l'essai : bon intitulé et début dans plus de 2 h."""
    name = course_name.lower()
    return any(k in name for k in TRIAL_COURSE_KEYWORDS) and start - now >= TRIAL_CUTOFF


def slot_label(course: Course) -> str:
    start = as_paris(course.start_time)
    return f"{_JOURS[start.weekday()]} {start:%d/%m} · {start:%Hh%M} · {course.name}"


class TrialSlotOut(BaseModel):
    id: int
    label: str


@router.get("/courses", response_model=list[TrialSlotOut])
def trial_courses(db: Session = Depends(get_db)):
    """Créneaux proposables dans le formulaire : ouverts à l'essai et non complets."""
    now = now_utc()
    courses = (
        db.query(Course)
        .filter(Course.start_time > now, Course.start_time < now + TRIAL_HORIZON)
        .order_by(Course.start_time)
        .all()
    )
    return [
        TrialSlotOut(id=c.id, label=slot_label(c))
        for c in courses
        if is_trial_open(c.name, as_utc(c.start_time), now)
        and waitlist_service.confirmed_count(c.id, db) < c.max_capacity
    ]


class TrialIn(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    course_id: Optional[int] = None  # None : créneau du formulaire devenu obsolète
    form_url: str = ""


@router.post("")
def book_trial(data: TrialIn, db: Session = Depends(get_db)):
    """Réserve l'essai s'il reste de la place, et prévient la personne par email."""
    first_name = data.first_name.strip()
    email = data.email.lower()
    course = db.get(Course, data.course_id) if data.course_id else None

    if db.query(AccessPass).filter(
        AccessPass.email == email, AccessPass.pass_type == TRIAL_PASS
    ).first():
        status = "already_used"
        reason = (
            "Tu as déjà profité de ton cours d'essai. Pour continuer, abonne-toi "
            f'depuis <a href="{settings.SIGNUP_URL}">l\'application</a> ou à l\'accueil.'
        )
    elif course is None or not is_trial_open(course.name, as_utc(course.start_time), now_utc()):
        status = "unavailable"
        reason = "Ce créneau n'est plus ouvert : les inscriptions ferment 2 h avant le cours."
    elif waitlist_service.confirmed_count(course.id, db) >= course.max_capacity:
        status = "full"
        reason = f"Le cours {course.name} est complet."
    else:
        trial = AccessPass(
            email=email,
            pass_type=TRIAL_PASS,
            course_id=course.id,
            guest_name=f"{first_name} {data.last_name.strip()}".strip(),
            expires_at=course.end_time,
        )
        db.add(trial)
        db.commit()
        db.refresh(trial)
        print(f"[ESSAI] {trial.guest_name} <{email}> → {slot_label(course)}")
        # La place est prise même si l'email échoue : l'accueil voit l'essai
        # dans la liste des inscrits, on ne renvoie donc pas d'erreur.
        try:
            email_service.send_trial_confirmed(
                first_name,
                email,
                course.name,
                slot_label(course),
                guest_qr_url(trial.id, as_utc(trial.expires_at)),
            )
        except Exception as exc:
            print(f"[ESSAI] email NON envoyé à {email} : {type(exc).__name__}: {exc}")
        return {"status": "confirmed", "pass_id": trial.id}

    print(f"[ESSAI] {email} refusé ({status})")
    try:
        email_service.send_trial_refused(first_name, email, reason, data.form_url)
    except Exception as exc:
        print(f"[ESSAI] email NON envoyé à {email} : {type(exc).__name__}: {exc}")
    return {"status": status}
