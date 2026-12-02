"""Account reads shared by HTTP endpoints and domain services."""

from .models import Profile, User


def user_get(*, user_id: int) -> User | None:
    return User.objects.filter(pk=user_id).first()


def user_get_by_email(*, email: str, case_insensitive: bool = False) -> User | None:
    lookup = "email__iexact" if case_insensitive else "email"
    return User.objects.filter(**{lookup: email}).first()


def profile_get(*, user: User) -> Profile | None:
    return Profile.objects.select_related("user").filter(user=user).first()
