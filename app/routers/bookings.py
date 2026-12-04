from datetime import timedelta
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.timezone import as_utc, now_utc, paris_week_start
from app.database import get_db
from app.models.access_pass import (
    MULTI_ENTRY_PASSES,
    PACK_PASS,
    TRIAL_PASS,
    TWO_PER_WEEK_PASSES,
    AccessPass,
)
from app.models.booking import Booking, BookingStatus
from app.models.course import Course
from app.models.member import Member, MemberRole
from app.routers.members import get_current_member, require_admin
from app.schemas.booking_schema import BookingCreate, BookingOut, ParticipantOut
from app.schemas.course_schema import CourseOut
from app.schemas.member_schema import MemberOut
from app.services import (
    notification_service,
    pack_service,
    stripe_service,
    waitlist_service,
)

router = APIRouter(prefix="/bookings", tags=["Bookings"])


def _waitlist_position(booking: Booking, db: Session) -> int | None:
    """Rang du membre dans la liste d'attente du cours (1 = prochain promu)."""
    if booking.status != BookingStatus.waitlist:
        return None

    ahead = (
        db.query(Booking)
        .filter(
            Booking.course_id == booking.course_id,
            Booking.status == BookingStatus.waitlist,
            (Booking.booked_at < booking.booked_at)
            | ((Booking.booked_at == booking.booked_at) & (Booking.id < booking.id)),
        )
        .count()
    )
    return ahead + 1


def _spots_available(course: Course, db: Session) -> int:
    return max(0, course.max_capacity - waitlist_service.confirmed_count(course.id, db))


def _enrich_course(course: Course | None, db: Session) -> CourseOut | None:
    if course is None:
        return None

    out = CourseOut.model_validate(course)
    out.spots_available = _spots_available(course, db)

    coach = course.coach
    if coach is None and course.coach_id is not None:
        coach = db.query(Member).filter(Member.id == course.coach_id).first()

    if coach is not None:
        out.coach = MemberOut.model_validate(coach)
        out.coach_first_name = coach.first_name
        out.coach_last_name = coach.last_name
        out.coach_avatar_url = coach.avatar_url

    return out


def _enrich_booking(booking: Booking, db: Session) -> BookingOut:
    out = BookingOut.model_validate(booking)
    out.course = _enrich_course(booking.course, db)
    out.waitlist_position = _waitlist_position(booking, db)
    return out


# Comparaisons d'instants : voir app/core/timezone (les naïfs = heure de Paris).
_now_utc = now_utc
_as_aware_utc = as_utc


@router.get("/me", response_model=List[BookingOut])
def my_bookings(
    current: Member = Depends(get_current_member),
    db: Session = Depends(get_db),
):
    bookings = (
        db.query(Booking)
        .filter(Booking.member_id == current.id)
        .order_by(Booking.booked_at.desc())
        .all()
    )
    return [_enrich_booking(booking, db) for booking in bookings]


@router.post("/", response_model=BookingOut, status_code=201)
def create_booking(
    data: BookingCreate,
    current: Member = Depends(get_current_member),
    db: Session = Depends(get_db),
):
    course = db.query(Course).filter(Course.id == data.course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Cours introuvable")

    if _as_aware_utc(course.start_time) < _now_utc():
        raise HTTPException(status_code=400, detail="Ce cours est déjà passé")

    # Un membre ne peut réserver que les cours de la semaine en cours (N) et de
    # la semaine suivante (N+1). Semaines civiles de Paris (lundi 00:00).
    booking_horizon = paris_week_start() + timedelta(days=14)  # lundi de N+2 (exclu)
    if _as_aware_utc(course.start_time) >= booking_horizon:
        raise HTTPException(
            status_code=400,
            detail="Vous ne pouvez réserver que les cours de la semaine en cours et de la semaine suivante",
        )

    existing = (
        db.query(Booking)
        .filter(
            Booking.member_id == current.id,
            Booking.course_id == data.course_id,
            Booking.status.in_([BookingStatus.confirmed, BookingStatus.waitlist]),
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Vous êtes déjà inscrit à ce cours")

    # Réserver exige d'être à jour : abonnement Stripe actif/essai (vérifié en
    # direct, même contrôle que le QR à l'entrée), ou un pass encore valide
    # (mensuel multi-entrées, ou à l'unité non consommé). Le staff est exempté.
    month_pass_limit = None
    gate_pass = None
    if current.role == MemberRole.member:
        allowed, reason = stripe_service.check_member_access(current, db)
        if not allowed:
            # Pass à durée d'abord : on ne brûle un cours de carnet que s'il
            # n'existe aucun autre droit d'accès valide.
            gate_pass = (
                db.query(AccessPass)
                .filter(
                    AccessPass.email == current.email,
                    AccessPass.expires_at > _now_utc(),
                    or_(
                        AccessPass.pass_type.in_(tuple(MULTI_ENTRY_PASSES)),
                        and_(
                            AccessPass.pass_type == "drop_in",
                            AccessPass.consumed_at.is_(None),
                        ),
                    ),
                )
                .order_by(AccessPass.expires_at.desc())
                .first()
            )
            if gate_pass is None:
                # Carnet : le plus proche de l'expiration en premier, pour ne
                # pas laisser périmer des cours déjà payés.
                gate_pass = (
                    db.query(AccessPass)
                    .filter(
                        AccessPass.email == current.email,
                        AccessPass.expires_at > _now_utc(),
                        AccessPass.pass_type == PACK_PASS,
                        AccessPass.credits_remaining > 0,
                    )
                    .order_by(AccessPass.expires_at.asc())
                    .first()
                )
            if gate_pass is None:
                raise HTTPException(
                    status_code=403,
                    detail=f"Réservation impossible : {reason}",
                )
            if gate_pass.pass_type in TWO_PER_WEEK_PASSES:
                month_pass_limit = 2

    weekly_limit = getattr(current, "weekly_booking_limit", None)
    if month_pass_limit is not None:
        weekly_limit = (
            month_pass_limit if weekly_limit is None
            else min(weekly_limit, month_pass_limit)
        )
    if weekly_limit is not None and weekly_limit > 0:
        # Semaine civile de Paris du cours visé.
        week_start = paris_week_start(_as_aware_utc(course.start_time))
        week_end = week_start + timedelta(days=7)

        week_count = (
            db.query(Booking)
            .join(Course, Booking.course_id == Course.id)
            .filter(
                Booking.member_id == current.id,
                Booking.status == BookingStatus.confirmed,
                Course.start_time >= week_start,
                Course.start_time < week_end,
            )
            .count()
        )
        if week_count >= weekly_limit:
            raise HTTPException(
                status_code=400,
                detail=f"Limite hebdomadaire atteinte : {weekly_limit} cours par semaine",
            )

    status = (
        BookingStatus.confirmed
        if waitlist_service.confirmed_count(data.course_id, db) < course.max_capacity
        else BookingStatus.waitlist
    )

    booking = Booking(member_id=current.id, course_id=data.course_id, status=status)
    db.add(booking)
    db.commit()
    db.refresh(booking)

    # Carnet : un cours est décompté dès la réservation (liste d'attente
    # comprise) et rendu si le membre se désinscrit.
    if gate_pass is not None and gate_pass.pass_type == PACK_PASS:
        pack_service.consume(booking, gate_pass, db)

    if status == BookingStatus.waitlist:
        position = _waitlist_position(booking, db)
        notification_service.notify_waitlist_joined(db, current, course, position or 1)
    # Pas d'email de confirmation : la réservation est visible dans l'app,
    # et le club préfère réserver les emails aux informations utiles.
    return _enrich_booking(booking, db)


@router.delete("/{booking_id}", response_model=BookingOut)
def cancel_booking(
    booking_id: int,
    current: Member = Depends(get_current_member),
    db: Session = Depends(get_db),
):
    booking = (
        db.query(Booking)
        .filter(Booking.id == booking_id, Booking.member_id == current.id)
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Réservation introuvable")
    if booking.status == BookingStatus.cancelled:
        raise HTTPException(status_code=400, detail="Réservation déjà annulée")
    if booking.course and _as_aware_utc(booking.course.start_time) <= _now_utc():
        raise HTTPException(status_code=400, detail="Impossible d'annuler un cours déjà commencé")

    booking.status = BookingStatus.cancelled
    booking.cancelled_at = _now_utc()
    db.commit()

    # Carnet : le cours est rendu, quelle que soit l'heure d'annulation.
    pack_service.refund(booking, db)

    # Une place s'est libérée → promeut le(s) premier(s) de la liste d'attente.
    if booking.course:
        waitlist_service.promote_waitlist(booking.course, db)

    db.refresh(booking)
    return _enrich_booking(booking, db)


@router.get("/course/{course_id}", response_model=List[ParticipantOut])
def course_bookings(
    course_id: int,
    current: Member = Depends(get_current_member),
    db: Session = Depends(get_db),
):
    """Liste des inscrits d'un cours — réservée au coach assigné et aux admins."""
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Cours introuvable")

    is_admin = current.role == MemberRole.admin
    is_assigned_coach = course.coach_id == current.id
    if not (is_admin or is_assigned_coach):
        raise HTTPException(status_code=403, detail="Accès réservé au coach du cours ou aux admins")

    rows = (
        db.query(Booking, Member)
        .join(Member, Booking.member_id == Member.id)
        .filter(
            Booking.course_id == course_id,
            Booking.status.in_([BookingStatus.confirmed, BookingStatus.waitlist]),
        )
        .order_by(Booking.booked_at)
        .all()
    )
    participants = [
        (b.status != BookingStatus.confirmed, b.booked_at, ParticipantOut(
            first_name=m.first_name,
            last_name=m.last_name,
            avatar_url=m.avatar_url,
            status=b.status,
            checked_in=b.checked_in_at is not None,
        ))
        for b, m in rows
    ]
    # Cours d'essai (Google Form, sans compte) : affichés parmi les confirmés.
    trials = (
        db.query(AccessPass)
        .filter(AccessPass.course_id == course_id, AccessPass.pass_type == TRIAL_PASS)
        .all()
    )
    for p in trials:
        first, _, last = (p.guest_name or p.email).partition(" ")
        participants.append((False, p.created_at, ParticipantOut(
            first_name=first,
            last_name=f"{last} (cours d'essai)".strip(),
            status=BookingStatus.confirmed,
            checked_in=p.consumed_at is not None,
        )))
    # Confirmés d'abord, puis liste d'attente (dans l'ordre d'arrivée).
    participants.sort(key=lambda t: t[:2])
    return [p for _, _, p in participants]
