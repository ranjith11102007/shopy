"""Authentication views for SHOPY."""

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView

from .forms import RegisterForm, ShopyAuthenticationForm


class RegisterView(CreateView):
    """Create a standard Django user account and send them to sign in."""

    form_class = RegisterForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("accounts:login")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            messages.info(request, "You are already signed in.")
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            "Your account was created. You can now sign in.",
        )
        return response


class ShopyLoginView(LoginView):
    """Authenticate users with Django's built-in, CSRF-protected login flow."""

    template_name = "accounts/login.html"
    authentication_form = ShopyAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(
            self.request,
            f"Welcome back, {form.get_user().username}!",
        )
        return super().form_valid(form)


@login_required
def dashboard(request):
    """A small account overview that also demonstrates protected access."""
    return render(request, "accounts/dashboard.html")


@login_required
@require_POST
def logout_view(request):
    """Sign out only in response to a POST request that carries a CSRF token."""
    logout(request)
    messages.success(request, "You have been signed out.")
    return redirect("home")
