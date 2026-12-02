from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import FormView
from django.contrib.auth import login

from django.core.exceptions import ValidationError

from .forms import CustomUserCreationForm
from . import services


class RegisterView(FormView):
    """
    Managing registration of new users
    """

    template_name = "registration/register.html"
    form_class = CustomUserCreationForm
    success_url = reverse_lazy("filemanager:home")

    def form_valid(self, form):
        try:
            user = services.user_create(
                email=form.cleaned_data["email"],
                password=form.cleaned_data["password1"],
            )
        except ValidationError as error:
            form.add_error(None, error.messages)
            return self.form_invalid(form)
        if user is not None:
            # login user after successful registration
            login(self.request, user)
        return super().form_valid(form)

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(self.success_url)
        return super().get(request, *args, **kwargs)
