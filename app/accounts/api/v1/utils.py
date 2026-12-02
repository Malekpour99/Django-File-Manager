"""Compatibility adapters; account operations live in accounts.services."""

from django.contrib.sites.shortcuts import get_current_site
from rest_framework import status
from rest_framework.response import Response

from accounts import services


def token_error_response(error, *, confirmation=False):
    messages = {
        "expired": "Token has been expired",
        "signature": "Token is not valid",
        "malformed": "Token decode error",
    }
    if confirmation:
        return Response(
            {"detail": messages[error.reason]}, status=status.HTTP_400_BAD_REQUEST
        )
    return Response(
        {"details": messages[error.reason], "valid_token": False},
        status=status.HTTP_400_BAD_REQUEST
        if error.reason == "malformed"
        else status.HTTP_401_UNAUTHORIZED,
    )


class TokenHandler:
    @staticmethod
    def get_tokens_for_user(user):
        return services.access_token_create(user=user)

    @staticmethod
    def Validate_jwt_access_token(token):
        try:
            return True, services.access_token_user_id(token=token)
        except services.InvalidAccountToken as error:
            return token_error_response(error)


class EmailSender:
    @staticmethod
    def send_activation_email(request, user):
        services.activation_email_send(
            user=user,
            domain=get_current_site(request).domain,
            protocol="https" if request.is_secure() else "http",
        )

    @staticmethod
    def send_resetpassword_email(request, user):
        services.password_reset_email_send(
            user=user,
            domain=get_current_site(request).domain,
            protocol="https" if request.is_secure() else "http",
        )
