from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import jwt
import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from accounts import selectors, services
from accounts.api.v1 import serializers, views
from accounts.models import Profile, User


@pytest.fixture
def user():
    return User(pk=1, email="user@example.com", is_verified=True)


def test_user_creation_validates_before_persisting(monkeypatch):
    create = Mock()
    monkeypatch.setattr(services.User.objects, "create_user", create)
    with pytest.raises(ValidationError):
        services.user_create(email="user@example.com", password="123")
    create.assert_not_called()


def test_user_creation_uses_atomic_manager_operation(monkeypatch, user):
    monkeypatch.setattr(services.transaction, "atomic", nullcontext)
    create = Mock(return_value=user)
    monkeypatch.setattr(services.User.objects, "create_user", create)
    assert (
        services.user_create(email=user.email, password="uncommon-safe-pass-2986")
        is user
    )
    create.assert_called_once_with(email=user.email, password="uncommon-safe-pass-2986")


def test_registration_schedules_email_after_commit(monkeypatch, user):
    monkeypatch.setattr(services.transaction, "atomic", nullcontext)
    monkeypatch.setattr(services, "user_create", Mock(return_value=user))
    callbacks = []
    monkeypatch.setattr(services.transaction, "on_commit", callbacks.append)
    send = Mock()
    monkeypatch.setattr(services, "activation_email_send", send)
    result = services.user_register(
        email=user.email, password="safe", domain="example.com", protocol="https"
    )
    assert result is user
    send.assert_not_called()
    callbacks[0]()
    send.assert_called_once_with(user=user, domain="example.com", protocol="https")


def test_password_change_rejects_incorrect_old_password_without_saving(
    monkeypatch, user
):
    monkeypatch.setattr(user, "check_password", Mock(return_value=False))
    save = Mock()
    monkeypatch.setattr(user, "save", save)
    with pytest.raises(ValidationError) as error:
        services.user_password_change(
            user=user, old_password="wrong", new_password="different-password"
        )
    assert error.value.message_dict == {"old_password": ["Wrong password."]}
    save.assert_not_called()


def test_password_change_hashes_before_saving(monkeypatch, user):
    user.set_password("old-password")
    save = Mock()
    monkeypatch.setattr(user, "save", save)
    services.user_password_change(
        user=user, old_password="old-password", new_password="safe-new-password-2814"
    )
    assert user.check_password("safe-new-password-2814")
    save.assert_called_once()


@pytest.mark.parametrize(
    "payload", [{}, {"user_id": None}, {"user_id": True}, {"user_id": "invalid"}]
)
def test_signed_token_requires_valid_user_id(payload):
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")
    with pytest.raises(services.InvalidAccountToken, match="malformed"):
        services.access_token_user_id(token=token)


def test_expired_token_has_explicit_domain_error():
    token = jwt.encode(
        {"user_id": 1, "exp": timezone.now() - timedelta(seconds=1)},
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    with pytest.raises(services.InvalidAccountToken, match="expired"):
        services.access_token_user_id(token=token)


def test_reset_request_for_unknown_email_does_not_send_email(monkeypatch):
    monkeypatch.setattr(services, "user_get_by_email", Mock(return_value=None))
    send = Mock()
    monkeypatch.setattr(services, "password_reset_email_send", send)
    services.password_reset_request(
        email="unknown@example.com", domain="example.com", protocol="https"
    )
    send.assert_not_called()


def test_activation_resend_rejects_verified_user(monkeypatch, user):
    monkeypatch.setattr(services, "user_get_by_email", Mock(return_value=user))
    send = Mock()
    monkeypatch.setattr(services, "activation_email_send", send)
    with pytest.raises(ValidationError):
        services.activation_email_resend(
            email=user.email, domain="example.com", protocol="https"
        )
    send.assert_not_called()


def test_profile_update_does_not_accept_user_or_id_changes(monkeypatch):
    profile = Profile(user_id=1, pk=4, first_name="before")
    monkeypatch.setattr(profile, "save", Mock())
    result = services.profile_update(
        profile=profile, data={"user_id": 2, "id": 99, "first_name": "after"}
    )
    assert result.user_id == 1
    assert result.pk == 4
    assert result.first_name == "after"
    profile.save.assert_called_once()


def test_user_selector_uses_case_insensitive_lookup_when_requested(monkeypatch):
    query = Mock()
    filter_users = Mock(return_value=query)
    monkeypatch.setattr(selectors.User.objects, "filter", filter_users)
    assert (
        selectors.user_get_by_email(email="Test@Example.com", case_insensitive=True)
        is query.first.return_value
    )
    filter_users.assert_called_once_with(email__iexact="Test@Example.com")


def test_password_endpoint_delegates_to_service(monkeypatch, user):
    change = Mock()
    monkeypatch.setattr(views.services, "user_password_change", change)
    request = APIRequestFactory().put(
        "/change-password/",
        {
            "old_password": "old",
            "new_password": "new-password",
            "new_password1": "new-password",
        },
        format="json",
    )
    force_authenticate(request, user=user)
    response = views.ChangePasswordAPIView.as_view()(request)
    assert response.status_code == 200
    assert response.data == {"details": "password changed successfully"}
    change.assert_called_once_with(
        user=user, old_password="old", new_password="new-password"
    )


def test_malformed_activation_token_returns_api_error():
    request = APIRequestFactory().get("/activation/not-a-token")
    response = views.ActivationAPIView.as_view()(request, token="not-a-token")
    assert response.status_code == 400
    assert response.data["valid_token"] is False


def test_profile_endpoint_uses_selector_and_update_service(monkeypatch, user):
    profile = SimpleNamespace(
        pk=1, user=user, first_name="Before", last_name="User", bio="", image=None
    )
    get_profile = Mock(return_value=profile)
    monkeypatch.setattr(views.selectors, "profile_get", get_profile)
    update = Mock(return_value=profile)
    monkeypatch.setattr(views.services, "profile_update", update)
    request = APIRequestFactory().patch(
        "/profile/", {"first_name": "After"}, format="json"
    )
    force_authenticate(request, user=user)
    response = views.ProfileAPIView.as_view()(request)
    assert response.status_code == 200
    get_profile.assert_called_once_with(user=user)
    update.assert_called_once_with(profile=profile, data={"first_name": "After"})


def test_registration_serializer_delegates_creation(monkeypatch, user):
    create = Mock(return_value=user)
    monkeypatch.setattr(serializers.services, "user_create", create)
    result = serializers.RegistrationSerializer().create(
        {"email": user.email, "password": "secret", "password1": "secret"}
    )
    assert result is user
    create.assert_called_once_with(email=user.email, password="secret")


def test_profile_service_validates_field_lengths_without_saving(monkeypatch, user):
    profile = Profile(user=user, first_name="before")
    save = Mock()
    monkeypatch.setattr(profile, "save", save)
    with pytest.raises(ValidationError):
        services.profile_update(profile=profile, data={"first_name": "x" * 251})
    assert profile.first_name == "before"
    save.assert_not_called()


def test_jwt_endpoint_keeps_invalid_credentials_status(monkeypatch):
    monkeypatch.setattr(services, "authenticate", Mock(return_value=None))
    request = APIRequestFactory().post(
        "/jwt/create/",
        {"email": "user@example.com", "password": "wrong"},
        format="json",
    )
    response = views.CustomTokenObtainPairView.as_view()(request)
    assert response.status_code == 401
    assert "detail" in response.data


def test_password_confirmation_preserves_expired_token_error():
    token = jwt.encode(
        {"user_id": 1, "exp": timezone.now() - timedelta(seconds=1)},
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    request = APIRequestFactory().post(
        "/reset-password/confirm/",
        {
            "token": token,
            "password": "new-password",
            "confirm_password": "new-password",
        },
        format="json",
    )
    response = views.ResetPasswordConfirmAPIView.as_view()(request)
    assert response.status_code == 400
    assert response.data == {"detail": "Token has been expired"}
