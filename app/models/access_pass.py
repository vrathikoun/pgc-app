"""Pass d'accès à l'unité (cours payé à l'unité, hors abonnement).

Un paiement Stripe unique crée un pass valable quelques jours et à usage
unique : il est « consommé » au premier scan validé à l'accueil. Le lien avec
le membre se fait par email (le paiement peut précéder la création du compte).
"""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, func

from app.database import Base

# Pass multi-entrées (jamais consommés au scan) → libellé affiché à l'accueil.
# Ajouter un nouveau type de pass ici suffit : réservation et scan s'y adaptent.
MULTI_ENTRY_PASSES = {
    "month_unlimited": "mensuel illimité",
    "month_two_per_week": "mensuel 2 cours/sem",
    "year_unlimited": "annuel illimité",
    "year_two_per_week": "annuel 2 cours/sem",
    "ten_months_unlimited": "10 mois illimité",
    "eight_months_two_per_week": "8 mois 2 cours/sem",
    "five_months_two_per_week": "5 mois 2 cours/sem",
}

# Pass qui plafonnent à 2 cours par semaine.
TWO_PER_WEEK_PASSES = {
    "month_two_per_week",
    "year_two_per_week",
    "eight_months_two_per_week",
    "five_months_two_per_week",
}

# Pass donnant un accès illimité (par opposition aux formules 2 cours/semaine).
UNLIMITED_PASSES = {"month_unlimited", "year_unlimited", "ten_months_unlimited"}

# Carnet de cours : un crédit consommé par réservation (et rendu à l'annulation),
# jamais au scan — le décompte ne dépend pas de la présence d'un coach à l'accueil.
PACK_PASS = "pack"

# Cours d'essai (Google Form, sans compte) : une place sur un cours précis,
# QR envoyé par email, consommé au scan. Payé à l'accueil, jamais dans l'app.
TRIAL_PASS = "trial"


class AccessPass(Base):
    __tablename__ = "access_passes"

    id = Column(Integer, primary_key=True, index=True)
    # Lien par email : le pass peut être acheté avant la création du compte.
    email = Column(String, index=True, nullable=False)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=True)

    # drop_in : 1 entrée, consommé au scan (défaut historique).
    # Les autres types (voir MULTI_ENTRY_PASSES) sont multi-entrées jusqu'à
    # leur date d'expiration, jamais consommés, renouvellement manuel.
    pass_type = Column(String, nullable=False, default="drop_in")

    # Carnets uniquement : cours restants. NULL pour les autres types de pass.
    credits_remaining = Column(Integer, nullable=True)

    # Cours d'essai uniquement : cours réservé et nom saisi dans le formulaire.
    # Sans clé étrangère : supprimer un cours ne doit pas échouer à cause d'un essai.
    course_id = Column(Integer, nullable=True, index=True)
    guest_name = Column(String, nullable=True)

    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)

    stripe_payment_id = Column(String, nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
