from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Polo Grappling Club"
    DEBUG: bool = False
    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""

    # Email SMTP
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = "polograpplingclub@gmail.com"

    # Push notifications (Firebase Cloud Messaging)
    # Colle ici le JSON complet du compte de service Firebase (sur une seule ligne).
    # Laisser vide => les push sont simplement loguées, jamais envoyées (comme DEBUG pour les emails).
    FIREBASE_CREDENTIALS_JSON: str = ""

    # Secret protégeant l'endpoint des tâches planifiées (rappels 24h).
    # Le cron externe doit envoyer ce secret dans l'en-tête X-Cron-Secret.
    CRON_SECRET: str = ""

    # Alerte « cours plein » : envoyée à H-8 et H-4 aux inscrits d'un cours
    # complet dont la liste d'attente dépasse ce nombre de personnes.
    WAITLIST_ALERT_THRESHOLD: int = 5

    # Contrôle d'accès
    # Durée de validité d'un pass « cours à l'unité » (jours).
    DROP_IN_PASS_VALIDITY_DAYS: int = 7
    # Au-dessus de ce montant, un paiement n'est jamais un cours à l'unité.
    PASS_DROP_IN_MAX_CENTS: int = 5000  # 50 €
    # Montants Stripe (centimes) → mapping abonnement. Adapter si tes tarifs changent.
    PRICE_UNLIMITED_CENTS: int = 9000    # 90 € illimité
    PRICE_TWO_PER_WEEK_CENTS: int = 6500  # 65 € 2 cours/semaine
    # Pass mensuels sans engagement (paiement unique, 30 jours glissants).
    PRICE_MONTH_UNLIMITED_CENTS: int = 15000     # 150 € illimité 1 mois
    PRICE_MONTH_TWO_PER_WEEK_CENTS: int = 10000  # 100 € 2 cours/sem 1 mois
    MONTH_PASS_VALIDITY_DAYS: int = 30
    # Carnets de cours (paiement unique) : montant en centimes → nombre de cours.
    PACK_PRICES_CENTS: dict[int, int] = {
        2500: 1,     # 25 €  → 1 cours
        11000: 5,    # 110 € → 5 cours
        20000: 10,   # 200 € → 10 cours
        35000: 20,   # 350 € → 20 cours
    }
    PACK_VALIDITY_DAYS: int = 365

    # Accès illimité payé d'avance pour 10 mois.
    PRICE_TEN_MONTHS_UNLIMITED_CENTS: int = 90000   # 900 €
    TEN_MONTHS_VALIDITY_DAYS: int = 305

    # 2 cours/semaine payés d'avance pour 8 mois ou 5 mois.
    PRICE_EIGHT_MONTHS_TWO_PER_WEEK_CENTS: int = 52000   # 520 €
    EIGHT_MONTHS_VALIDITY_DAYS: int = 244
    PRICE_FIVE_MONTHS_TWO_PER_WEEK_CENTS: int = 32500    # 325 €
    FIVE_MONTHS_VALIDITY_DAYS: int = 153

    # Tarifs qui n'ouvrent AUCUN droit dans l'app : stages, camps,
    # régularisations. Identifiés par leur référence Stripe et non par leur
    # montant, car deux produits peuvent partager un prix (le camp à 100 €
    # vaut autant que le pass mensuel 2 cours/semaine).
    PRICE_IDS_WITHOUT_ACCESS: set[str] = {
        "price_1UODf8CcpLCxe1ZxwqVSmhXM",  # Stage Selma Essahli Vik
        "price_1UIOaNCcpLCxe1ZxMcGW1z8R",  # Camp Europe NoGi IBJJF 2026
        "price_1UHVL7CcpLCxe1ZxGpTfPE2y",  # Régularisation Malek
    }

    # Formules annuelles payées d'avance (engagement 1 an).
    PRICE_YEAR_UNLIMITED_CENTS: int = 108000     # 1080 € illimité 1 an
    PRICE_YEAR_TWO_PER_WEEK_CENTS: int = 78000   # 780 € 2 cours/sem 1 an
    YEAR_PASS_VALIDITY_DAYS: int = 365
    # Open mat : jauge extérieurs par semaine, et lien de secours si l'API
    # Stripe est injoignable au moment de la redirection /openmat.
    OPEN_MAT_CAPACITY: int = 5
    OPEN_MAT_PRICE_CENTS: int = 500
    OPEN_MAT_URL: str = "https://buy.stripe.com/4gM7sKdFd6WM6fy1sc0Jq0i"
    # Lien envoyé par email après paiement pour créer son compte (app web).
    SIGNUP_URL: str = "https://app.polograpplingclub.com"
    # URL publique de l'API (pour construire les liens d'avatars servis en base).
    PUBLIC_API_URL: str = "https://pgc-app.onrender.com"
    # Fiche App Store (lien de téléchargement iOS dans les emails).
    APP_STORE_URL: str = "https://apps.apple.com/fr/app/id6795164799"
    # Fiche Play Store (lien de téléchargement Android dans les emails).
    PLAY_STORE_URL: str = "https://play.google.com/store/apps/details?id=com.pgcapp.pgc_app"

    class Config:
        env_file = ".env"


settings = Settings()