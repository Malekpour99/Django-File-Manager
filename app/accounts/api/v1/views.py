from django.contrib.sites.shortcuts import get_current_site
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework_simplejwt.views import TokenObtainPairView

from accounts import selectors, services
from accounts.models import User
from .utils import token_error_response
from .serializers import (
    ActivationResendSerializer,
    ChangePasswordSerializer,
    CustomAuthTokenSerializer,
    CustomTokenObtainPairSerializer,
    ProfileSerializer,
    RegistrationSerializer,
    ResetPasswordConfirmSerializer,
    ResetPasswordSerializer,
)


def _email_context(request):
    return {
        "domain": get_current_site(request).domain,
        "protocol": "https" if request.is_secure() else "http",
    }


class DomainErrorsMixin:
    def handle_exception(self, exc):
        if isinstance(exc, DjangoValidationError):
            detail = (
                exc.message_dict
                if hasattr(exc, "message_dict")
                else {"non_field_errors": exc.messages}
            )
            exc = serializers.ValidationError(detail)
        elif isinstance(exc, services.InvalidAccountToken):
            return token_error_response(
                exc, confirmation=getattr(self, "token_confirmation_error", False)
            )
        elif isinstance(exc, User.DoesNotExist):
            exc = NotFound("User not found.")
        return super().handle_exception(exc)


class UserRegistration(DomainErrorsMixin, GenericAPIView):
    serializer_class = RegistrationSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.user_register(
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
            **_email_context(request),
        )
        return Response({"email": user.email}, status=status.HTTP_201_CREATED)


class ChangePasswordAPIView(DomainErrorsMixin, GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ChangePasswordSerializer

    def put(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services.user_password_change(
            user=request.user,
            old_password=data["old_password"],
            new_password=data["new_password"],
        )
        return Response({"details": "password changed successfully"})


class CustomObtainAuthToken(DomainErrorsMixin, ObtainAuthToken):
    serializer_class = CustomAuthTokenSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        token = services.auth_token_get_or_create(user=user)
        return Response({"token": token.key, "user_id": user.pk, "email": user.email})


class CustomDiscardAuthToken(DomainErrorsMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if services.auth_token_discard(user=request.user):
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(
            {"detail": "Token does not exist"}, status=status.HTTP_404_NOT_FOUND
        )


class CustomTokenObtainPairView(DomainErrorsMixin, TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


class ActivationAPIView(DomainErrorsMixin, APIView):
    def get(self, request, token, *args, **kwargs):
        activated = services.user_activate(token=token)
        message = (
            "Your account has been verified and activated"
            if activated
            else "Your account has already been verified and is active"
        )
        return Response({"details": message})


class ActivationResendAPIView(DomainErrorsMixin, GenericAPIView):
    serializer_class = ActivationResendSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.activation_email_resend(
            email=serializer.validated_data["email"], **_email_context(request)
        )
        return Response({"details": "Activation link resend was successful"})


class ProfileAPIView(DomainErrorsMixin, RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ProfileSerializer

    def get_object(self):
        profile = selectors.profile_get(user=self.request.user)
        if profile is None:
            raise NotFound()
        self.check_object_permissions(self.request, profile)
        return profile

    def perform_update(self, serializer):
        serializer.instance = services.profile_update(
            profile=serializer.instance, data=serializer.validated_data
        )


class ResetPasswordAPIView(DomainErrorsMixin, GenericAPIView):
    serializer_class = ResetPasswordSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.password_reset_request(
            email=serializer.validated_data["email"], **_email_context(request)
        )
        return Response({"details": "reset password link was sent to you."})


class ResetPasswordValidateAPIView(DomainErrorsMixin, APIView):
    def get(self, request, token, *args, **kwargs):
        services.access_token_user_id(token=token)
        return Response({"token": token, "valid_token": True})


class ResetPasswordConfirmAPIView(DomainErrorsMixin, GenericAPIView):
    token_confirmation_error = True
    serializer_class = ResetPasswordConfirmSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services.user_password_reset(token=data["token"], password=data["password"])
        return Response({"details": "Reset password was successful"})
