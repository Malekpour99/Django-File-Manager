from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from accounts import services
from accounts.models import Profile, User


def _service_validation(function, **kwargs):
    try:
        return function(**kwargs)
    except DjangoValidationError as error:
        detail = (
            error.message_dict if hasattr(error, "message_dict") else error.messages
        )
        raise serializers.ValidationError(detail) from error


class RegistrationSerializer(serializers.ModelSerializer):
    password1 = serializers.CharField(max_length=255, write_only=True)

    class Meta:
        model = User
        fields = ["email", "password", "password1"]
        extra_kwargs = {"password": {"write_only": True}}

    def validate(self, attrs):
        if attrs["password"] != attrs["password1"]:
            raise serializers.ValidationError({"detail": "Passwords do not match!"})
        return attrs

    def create(self, validated_data):
        return _service_validation(
            services.user_create,
            email=validated_data["email"],
            password=validated_data["password"],
        )


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True)
    new_password1 = serializers.CharField(required=True)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password1"]:
            raise serializers.ValidationError({"detail": "Passwords do not match!"})
        return attrs


class CustomAuthTokenSerializer(serializers.Serializer):
    email = serializers.CharField(write_only=True)
    password = serializers.CharField(
        style={"input_type": "password"}, trim_whitespace=False, write_only=True
    )
    token = serializers.CharField(read_only=True)

    def validate(self, attrs):
        attrs["user"] = _service_validation(
            services.user_authenticate,
            email=attrs["email"],
            password=attrs["password"],
            request=self.context.get("request"),
        )
        return attrs


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        try:
            return services.jwt_token_pair_create(
                email=attrs[self.username_field],
                password=attrs["password"],
                request=self.context.get("request"),
            )
        except DjangoValidationError as error:
            if getattr(error, "code", None) == "authorization":
                raise AuthenticationFailed(
                    "No active account found with the given credentials",
                    code="no_active_account",
                ) from error
            detail = (
                error.message_dict if hasattr(error, "message_dict") else error.messages
            )
            raise serializers.ValidationError(detail) from error


class ActivationResendSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)


class ProfileSerializer(serializers.ModelSerializer):
    email = serializers.CharField(source="user.email", read_only=True)

    class Meta:
        model = Profile
        fields = ["id", "email", "first_name", "last_name", "bio", "image"]

    def update(self, instance, validated_data):
        return _service_validation(
            services.profile_update, profile=instance, data=validated_data
        )


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)


class ResetPasswordConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(required=True)
    password = serializers.CharField(required=True)
    confirm_password = serializers.CharField(required=True)

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"detail": "Passwords do not match!"})
        return attrs
