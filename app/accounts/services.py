"""Account operations; services return domain values rather than HTTP responses."""

import jwt
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from mail_templated import EmailMessage
from rest_framework.authtoken.models import Token
from rest_framework_simplejwt.tokens import RefreshToken

from .emails import EmailThread
from .models import Profile, User
from .selectors import user_get, user_get_by_email


class InvalidAccountToken(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def password_validate(*, password: str, field: str = "password") -> None:
    try:
        validate_password(password)
    except ValidationError as error:
        raise ValidationError({field: error.messages}) from error


def user_create(*, email: str, password: str) -> User:
    email = User._meta.get_field("email").clean(email, None)
    password_validate(password=password)
    with transaction.atomic():
        return User.objects.create_user(email=email, password=password)


def access_token_create(*, user: User) -> str:
    return str(RefreshToken.for_user(user).access_token)


def access_token_user_id(*, token: str) -> int:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as error:
        raise InvalidAccountToken("expired") from error
    except jwt.InvalidSignatureError as error:
        raise InvalidAccountToken("signature") from error
    except jwt.InvalidTokenError as error:
        raise InvalidAccountToken("malformed") from error
    user_id = payload.get("user_id")
    if isinstance(user_id, bool) or not isinstance(user_id, (int, str)):
        raise InvalidAccountToken("malformed")
    try:
        return int(user_id)
    except (ValueError, OverflowError) as error:
        raise InvalidAccountToken("malformed") from error


def _email_send(*, user: User, template: str, domain: str, protocol: str) -> None:
    message = EmailMessage(
        template,
        {
            "protocol": protocol,
            "domain": domain,
            "token": access_token_create(user=user),
        },
        "admin@admin.com",
        to=[user.email],
    )
    EmailThread(message).start()


def activation_email_send(*, user: User, domain: str, protocol: str) -> None:
    _email_send(
        user=user,
        template="email/activation-email.tpl",
        domain=domain,
        protocol=protocol,
    )


def user_register(*, email: str, password: str, domain: str, protocol: str) -> User:
    with transaction.atomic():
        user = user_create(email=email, password=password)
        transaction.on_commit(
            lambda: activation_email_send(user=user, domain=domain, protocol=protocol)
        )
    return user


def activation_email_resend(*, email: str, domain: str, protocol: str) -> None:
    user = user_get_by_email(email=email)
    if user is None:
        raise ValidationError({"detail": "User does not exist"})
    if user.is_verified:
        raise ValidationError({"detail": "User is already verified and activated"})
    activation_email_send(user=user, domain=domain, protocol=protocol)


def user_activate(*, token: str) -> bool:
    user = user_get(user_id=access_token_user_id(token=token))
    if user is None:
        raise User.DoesNotExist
    if user.is_verified:
        return False
    user.is_verified = True
    user.save()
    return True


def user_authenticate(*, email: str, password: str, request=None) -> User:
    user = authenticate(request=request, username=email, password=password)
    if user is None:
        raise ValidationError(
            "Unable to log in with provided credentials.", code="authorization"
        )
    if not user.is_verified:
        raise ValidationError({"details": "User is not verified."})
    return user


def auth_token_get_or_create(*, user: User) -> Token:
    token, _ = Token.objects.get_or_create(user=user)
    return token


def auth_token_discard(*, user: User) -> bool:
    try:
        token = user.auth_token
    except ObjectDoesNotExist:
        return False
    token.delete()
    return True


def user_password_change(*, user: User, old_password: str, new_password: str) -> None:
    if not user.check_password(old_password):
        raise ValidationError({"old_password": "Wrong password."})
    password_validate(password=new_password, field="new_password")
    user.set_password(new_password)
    user.save()


def password_reset_email_send(*, user: User, domain: str, protocol: str) -> None:
    _email_send(
        user=user,
        template="email/resetpassword-email.tpl",
        domain=domain,
        protocol=protocol,
    )


def password_reset_request(*, email: str, domain: str, protocol: str) -> None:
    user = user_get_by_email(email=email, case_insensitive=True)
    if user is not None:
        password_reset_email_send(user=user, domain=domain, protocol=protocol)


def user_password_reset(*, token: str, password: str) -> None:
    user = user_get(user_id=access_token_user_id(token=token))
    if user is None:
        raise User.DoesNotExist
    password_validate(password=password, field="new_password")
    user.set_password(password)
    user.save()


def profile_update(*, profile: Profile, data: dict) -> Profile:
    cleaned = {}
    errors = {}
    for field in ("first_name", "last_name", "bio", "image"):
        if field in data:
            try:
                cleaned[field] = profile._meta.get_field(field).clean(
                    data[field], profile
                )
            except ValidationError as error:
                errors[field] = error.messages
    if errors:
        raise ValidationError(errors)
    for field, value in cleaned.items():
        setattr(profile, field, value)
    profile.save()
    return profile


def jwt_token_pair_create(*, email: str, password: str, request=None) -> dict:
    user = user_authenticate(email=email, password=password, request=request)
    refresh = RefreshToken.for_user(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
        "email": user.email,
        "user_id": user.pk,
    }
