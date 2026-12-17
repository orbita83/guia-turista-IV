"""Factories de teste para os models da aplicação."""

from datetime import UTC, datetime, timedelta

import factory

from app.models import Trip, User, UserKind, VisitedAttraction


class UserFactory(factory.Factory):
    """Fábrica de instâncias User sem dependência de sessão síncrona."""

    class Meta:
        model = User

    name = factory.Sequence(lambda n: f'Usuário {n}')
    kind = UserKind.local
    email = factory.Sequence(lambda n: f'usuario{n}@example.com')
    password_hash = '$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA'
    google_sub = None
    picture_url = None
    expires_at = None
    restores_user_id = None

    class Params:
        google = factory.Trait(
            kind=UserKind.google,
            email=factory.Sequence(lambda n: f'google{n}@example.com'),
            password_hash=None,
            google_sub=factory.Sequence(lambda n: f'google-sub-{n}'),
            picture_url='https://example.com/avatar.png',
        )
        visitante = factory.Trait(
            kind=UserKind.visitante,
            email=None,
            password_hash=None,
            google_sub=None,
            expires_at=factory.LazyFunction(
                lambda: datetime.now(UTC) + timedelta(hours=2)
            ),
        )


class TripFactory(factory.Factory):
    """Fábrica de instâncias Trip."""

    class Meta:
        model = Trip

    user_id = 1
    origin = 'Recife, PE'
    destination = 'Salvador, BA'
    payload = factory.LazyFunction(
        lambda: {
            'origem': 'Recife, PE',
            'destino': 'Salvador, BA',
            'clima': {'temperatura': '28 °C'},
        }
    )


class VisitedAttractionFactory(factory.Factory):
    """Fábrica de instâncias VisitedAttraction."""

    class Meta:
        model = VisitedAttraction

    attraction_id = factory.Sequence(lambda n: f'atrativo-{n}')
