from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import get_user_model

from . import services


class CustomUserCreationForm(UserCreationForm):
    """
    Form for creating a new user in our custom user model
    """

    class Meta:
        model = get_user_model()
        fields = ("email", "password1", "password2")

    def save(self, commit=True):
        if not commit:
            return super().save(commit=False)
        return services.user_create(
            email=self.cleaned_data["email"], password=self.cleaned_data["password1"]
        )
