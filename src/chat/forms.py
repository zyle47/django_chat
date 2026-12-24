from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.utils.text import slugify

from chat.services.rate_limit import is_rate_limited


class RateLimitedAuthMixin:
    """Limit password guesses per account, shared by the site and admin logins.

    Runs on the cleaned username, i.e. the exact value used for the lookup, so
    Unicode look-alikes that normalise to the same account share one counter.
    """

    def clean(self):
        username = self.cleaned_data.get("username")
        if username and is_rate_limited(f"rl:login:{username}", 10, 300):
            raise forms.ValidationError(
                "Too many login attempts. Try again in 5 minutes.",
                code="rate_limited",
            )
        return super().clean()


class RateLimitedAuthenticationForm(RateLimitedAuthMixin, AuthenticationForm):
    pass


class RateLimitedAdminAuthenticationForm(RateLimitedAuthMixin, AdminAuthenticationForm):
    pass


class EnterRoomForm(forms.Form):
    room_name = forms.CharField(
        max_length=80,
        error_messages={"required": "Please enter a valid room name."},
    )
    room_password = forms.CharField(max_length=128, required=False)
    message_lifetime = forms.CharField(required=False)

    def clean_room_name(self):
        slug = slugify(self.cleaned_data["room_name"])
        if not slug:
            raise forms.ValidationError("Please enter a valid room name.")
        return slug

    def clean_message_lifetime(self):
        raw = self.cleaned_data.get("message_lifetime", "")
        if raw.isdigit() and int(raw) > 0:
            return int(raw)
        return None
