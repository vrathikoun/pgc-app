"""Contrôle d'accès par QR code à l'accueil du club.

Principe :
- Le membre affiche dans l'app un QR contenant un jeton signé court (5 min),
  émis par `GET /access/my-qr`. Le jeton ne contient que l'id du membre + un
  scope dédié — pas d'info sensible, et il expire vite.
- L'accueil (staff coach/admin) scanne le QR et appelle `POST /access/verify`.
  Le statut d'abonnement est lu **en direct** en base (mis à jour par le
  webhook Stripe) : impossible de tricher avec une ancienne capture d'écran.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import create_access_token, decode_access_token
from app.core.timezone import PARIS, fmt_paris, now_paris
from app.database import get_db
from app.models.access_pass import MULTI_ENTRY_PASSES, PACK_PASS, TRIAL_PASS, AccessPass
from app.models.booking import Booking, BookingStatus
from app.models.course import Course
from app.models.member import Member, MemberRole
from app.routers.members import get_current_member
from app.services import stripe_service

router = APIRouter(prefix="/access", tags=["Access"])

# Scope dédié : empêche d'utiliser un jeton d'authentification normal comme QR.
_QR_SCOPE = "access_check"
_QR_TTL_SECONDS = 300  # 5 minutes

# Pass invité (open mat) : QR longue durée envoyé par email après paiement,
# lié à un AccessPass précis — pas besoin de compte ni d'app.
_GUEST_SCOPE = "guest_pass"


class AccessQrOut(BaseModel):
    token: str
    expires_in: int


@router.get("/my-qr", response_model=AccessQrOut)
def my_access_qr(current: Member = Depends(get_current_member)):
    """Jeton signé à encoder dans le QR du membre (valable 5 min)."""
    token = create_access_token(
        {"sub": str(current.id), "scope": _QR_SCOPE},
        expires_delta=timedelta(seconds=_QR_TTL_SECONDS),
    )
    return AccessQrOut(token=token, expires_in=_QR_TTL_SECONDS)


class AccessVerifyIn(BaseModel):
    token: str


class TodayBookingOut(BaseModel):
    course_name: str
    time: str  # ex. "10:00" (heure de Paris)
    status: str  # confirmed | waitlist


class AccessVerifyOut(BaseModel):
    allowed: bool
    member_id: int
    first_name: str
    last_name: str
    subscription_status: str
    subscription_plan: str
    reason: str
    today_bookings: list[TodayBookingOut] = []


def _require_staff(current: Member = Depends(get_current_member)) -> Member:
    if current.role not in (MemberRole.admin, MemberRole.coach):
        raise HTTPException(status_code=403, detail="Réservé au staff du club")
    return current


def _check_and_consume_pass(member: Member, db: Session) -> tuple[bool, str]:
    """Autorise si le membre a un pass « cours à l'unité » valide, et le consomme.

    Les pass sont liés par email (achat possible avant création du compte).
    Un pass déjà consommé récemment (< 4 h) reste accepté pour tolérer un
    double scan à l'accueil sans re-décompter d'entrée.
    """
    now = datetime.now(timezone.utc)

    # Pass multi-entrées (mensuel ou annuel, jamais consommé) : prioritaire.
    multi = (
        db.query(AccessPass)
        .filter(
            AccessPass.email == member.email,
            AccessPass.pass_type.in_(tuple(MULTI_ENTRY_PASSES)),
            AccessPass.expires_at > now,
        )
        .order_by(AccessPass.expires_at.desc())
        .first()
    )
    if multi:
        label = MULTI_ENTRY_PASSES[multi.pass_type]
        return True, f"Pass {label} — valable jusqu'au {multi.expires_at:%d/%m/%Y}"

    # Carnet : le cours a déjà été décompté à la réservation. L'entrée n'est
    # donc ouverte que si le membre a réservé un cours du jour — sinon un
    # carnet entamé servirait de passe-partout toute l'année.
    pack = (
        db.query(AccessPass)
        .filter(
            AccessPass.email == member.email,
            AccessPass.pass_type == PACK_PASS,
            AccessPass.expires_at > now,
        )
        .order_by(AccessPass.expires_at.asc())
        .first()
    )
    if pack:
        jour = now_paris().replace(hour=0, minute=0, second=0, microsecond=0)
        reserve_aujourdhui = (
            db.query(Booking)
            .join(Course, Booking.course_id == Course.id)
            .filter(
                Booking.member_id == member.id,
                Booking.status == BookingStatus.confirmed,
                Course.start_time >= jour.astimezone(PARIS),
                Course.start_time < (jour + timedelta(days=1)).astimezone(PARIS),
            )
            .first()
        )
        if reserve_aujourdhui:
            reste = pack.credits_remaining or 0
            if pack.member_id is None:
                pack.member_id = member.id
                db.commit()
            return True, f"Carnet — {reste} cours restant{'s' if reste > 1 else ''}"
        return False, "Carnet : aucune réservation pour aujourd'hui"

    pass_valide = (
        db.query(AccessPass)
        .filter(
            AccessPass.email == member.email,
            AccessPass.pass_type == "drop_in",
            AccessPass.consumed_at.is_(None),
            AccessPass.expires_at > now,
        )
        .order_by(AccessPass.expires_at.asc())
        .first()
    )
    if pass_valide:
        pass_valide.consumed_at = now
        if pass_valide.member_id is None:
            pass_valide.member_id = member.id
        db.commit()
        return True, "Cours à l'unité — pass validé"

    recent = (
        db.query(AccessPass)
        .filter(
            AccessPass.email == member.email,
            AccessPass.pass_type == "drop_in",
            AccessPass.consumed_at.isnot(None),
            AccessPass.consumed_at > now - timedelta(hours=4),
        )
        .first()
    )
    if recent:
        return True, "Cours à l'unité (déjà validé)"

    return False, ""


@router.get("/guest-qr/{token}", include_in_schema=False)
def guest_qr_image(token: str):
    """Image PNG du QR d'un pass invité (open mat) — liée dans l'email."""
    payload = decode_access_token(token)
    if not payload or payload.get("scope") != _GUEST_SCOPE:
        raise HTTPException(status_code=404, detail="QR introuvable")
    import io

    import qrcode

    buf = io.BytesIO()
    # .save(buf) sans kwarg : compatible backend Pillow (PNG par défaut) et pypng.
    qrcode.make(token).save(buf)
    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


def _verify_guest_pass(pass_id: int, db: Session) -> "AccessVerifyOut":
    """Scan d'un QR invité : consomme le pass à la première entrée."""
    now = datetime.now(timezone.utc)
    p = db.query(AccessPass).filter(AccessPass.id == pass_id).first()
    trial = p is not None and p.pass_type == TRIAL_PASS

    def out(allowed: bool, reason: str) -> AccessVerifyOut:
        if trial:
            first, _, last = (p.guest_name or "Invité").partition(" ")
            last, plan = f"{last} (cours d'essai)".strip(), "cours d'essai"
        else:
            first, last, plan = "Invité open mat", p.email if p else "?", "open mat"
        return AccessVerifyOut(
            allowed=allowed,
            member_id=0,
            first_name=first,
            last_name=last,
            subscription_status="invité",
            subscription_plan=plan,
            reason=reason,
            today_bookings=[],
        )

    if not p:
        return out(False, "Pass introuvable")
    if p.expires_at <= now:
        return out(False, f"Pass expiré le {fmt_paris(p.expires_at, '%d/%m')}")
    if p.consumed_at is None:
        p.consumed_at = now
        db.commit()
        if trial:
            return out(True, "Cours d'essai validé — à régler à l'accueil")
        return out(True, "Pass open mat validé — bonne session !")
    if now - p.consumed_at < timedelta(hours=4):
        return out(True, "Pass déjà validé (< 4 h) — re-scan toléré")
    return out(False, f"Pass déjà utilisé le {fmt_paris(p.consumed_at, '%d/%m à %H:%M')}")


@router.post("/verify", response_model=AccessVerifyOut)
def verify_access(
    data: AccessVerifyIn,
    _staff: Member = Depends(_require_staff),
    db: Session = Depends(get_db),
):
    """Vérifie un QR scanné à l'accueil et renvoie le droit d'accès en direct."""
    payload = decode_access_token(data.token)
    # QR invité (open mat) : pas de compte membre, validation du pass lié.
    if payload and payload.get("scope") == _GUEST_SCOPE and payload.get("pass"):
        return _verify_guest_pass(int(payload["pass"]), db)
    if not payload or payload.get("scope") != _QR_SCOPE or not payload.get("sub"):
        raise HTTPException(status_code=400, detail="QR code invalide ou expiré")

    member = db.query(Member).filter(Member.id == int(payload["sub"])).first()
    if not member:
        raise HTTPException(status_code=404, detail="Membre introuvable")

    if not member.is_active:
        allowed, reason = False, "Compte désactivé"
    else:
        # 1) Abonnement en cours payé (vérifié en direct chez Stripe).
        allowed, reason = stripe_service.check_member_access(member, db)
        # 2) Sinon, un pass « cours à l'unité » valide (consommé au scan).
        if not allowed:
            pass_ok, pass_reason = _check_and_consume_pass(member, db)
            if pass_ok:
                allowed, reason = True, pass_reason
            elif pass_reason:
                reason = pass_reason

    # Réservations du jour (heure de Paris) : permet à l'accueil de vérifier
    # que le membre assiste bien à un cours qu'il a réservé.
    day_start = now_paris().replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    today_rows = (
        db.query(Booking)
        .join(Course, Booking.course_id == Course.id)
        .filter(
            Booking.member_id == member.id,
            Booking.status.in_([BookingStatus.confirmed, BookingStatus.waitlist]),
            Course.start_time >= day_start.astimezone(PARIS),
            Course.start_time < day_end.astimezone(PARIS),
        )
        .order_by(Course.start_time)
        .all()
    )
    # Présence : le scan validé pointe les réservations confirmées du jour.
    if allowed:
        stamped = False
        now_utc = datetime.now(timezone.utc)
        for b in today_rows:
            if b.status == BookingStatus.confirmed and b.checked_in_at is None:
                b.checked_in_at = now_utc
                stamped = True
        if stamped:
            db.commit()

    today_bookings = [
        TodayBookingOut(
            course_name=b.course.name if b.course else "Cours",
            time=fmt_paris(b.course.start_time, "%H:%M") if b.course else "",
            status=b.status.value if hasattr(b.status, "value") else str(b.status),
        )
        for b in today_rows
    ]

    return AccessVerifyOut(
        allowed=allowed,
        member_id=member.id,
        first_name=member.first_name,
        last_name=member.last_name,
        today_bookings=today_bookings,
        subscription_status=member.subscription_status.value
        if hasattr(member.subscription_status, "value")
        else str(member.subscription_status),
        subscription_plan=member.subscription_plan.value
        if hasattr(member.subscription_plan, "value")
        else str(member.subscription_plan or "aucun"),
        reason=reason,
    )
