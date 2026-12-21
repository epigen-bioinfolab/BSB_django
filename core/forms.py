import re

from django import forms
from django.contrib.auth.forms import (AuthenticationForm, PasswordChangeForm,
                                       UserCreationForm)
from django.contrib.auth.models import User
from django.forms import BaseInlineFormSet, inlineformset_factory

from .models import (Award, Education, Experience, Profile, ProfessionalMembership,
                     Publication, ResearchActivity, HANDLE_RE)


def _style(fields):
    """Give every ordinary input the profile pages' input style (pf-input)."""
    skip = (forms.CheckboxInput, forms.ClearableFileInput, forms.HiddenInput)
    for field in fields.values():
        if not isinstance(field.widget, skip):
            field.widget.attrs.setdefault('class', 'pf-input')


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields)


# -------------------------------------------------------------------- username
USERNAME_RULES = ('Use 3 to 30 letters, numbers, hyphens or underscores. '
                  'It must start with a letter or number and cannot be only numbers.')
USERNAME_HELP = ('3-30 letters, numbers, hyphens or underscores. '
                 'It is also your public profile address.')


def clean_username_value(raw, user_pk=None):
    """One username per person; it is also the profile address.
    Stored in lowercase and unique ignoring case. Taken means taken: no "-2"."""
    name = (raw or '').strip().lower()
    if not re.match(HANDLE_RE, name):
        raise forms.ValidationError(USERNAME_RULES)
    users = User.objects.filter(username__iexact=name)
    profiles = Profile.objects.filter(handle=name)
    if user_pk is not None:
        users = users.exclude(pk=user_pk)
        profiles = profiles.exclude(user_id=user_pk)
    if users.exists() or profiles.exists():
        raise forms.ValidationError('This username is already taken.')
    return name


# ---------------------------------------------------------------- sign in / up
class SignInForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        'invalid_login': 'Wrong username, email or password. Check them and try again.',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        username = self.fields['username']
        username.label = 'Username or email'
        username.max_length = 254
        username.widget.attrs.update(
            {'class': 'form-control', 'placeholder': 'Username or email',
             'autofocus': True, 'maxlength': 254})
        self.fields['password'].widget.attrs.update(
            {'class': 'form-control', 'placeholder': 'Password'})


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ('username', 'email', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        placeholders = {
            'username': 'Username',
            'email': 'Email address',
            'password1': 'Password',
            'password2': 'Confirm password',
        }
        for name, field in self.fields.items():
            field.widget.attrs.update(
                {'class': 'form-control', 'placeholder': placeholders[name]})
            field.help_text = ''
        self.fields['username'].help_text = USERNAME_HELP
        self.fields['username'].widget.attrs.update(
            {'maxlength': 30, 'autocapitalize': 'none', 'autocomplete': 'username'})

    def clean_username(self):
        return clean_username_value(self.cleaned_data.get('username'))

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email


# ------------------------------------------------------------------- settings
class AccountSettingsForm(StyledModelForm):
    class Meta:
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].required = True
        self.fields['username'].help_text = (
            'You can sign in with this or with your email. It is also your public '
            'profile address, so changing it changes your profile link.')
        self.fields['username'].widget.attrs.update(
            {'maxlength': 30, 'autocapitalize': 'none', 'autocomplete': 'username'})

    def clean_username(self):
        return clean_username_value(self.cleaned_data.get('username'), self.instance.pk)

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        taken = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email


class StyledPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields)


# -------------------------------------------------------------------- profile
class ProfileForm(StyledModelForm):
    class Meta:
        model = Profile
        fields = (
            'full_name', 'designation', 'department', 'institution',
            'photo', 'bio', 'research_interests',
            'website', 'orcid', 'google_scholar',
            'phone', 'show_email', 'show_phone',
        )
        widgets = {'bio': forms.Textarea(attrs={'rows': 6})}


class DedupInlineFormSet(BaseInlineFormSet):
    """Never create a new entry that is identical to one the member already has
    (protects against double clicks on Save)."""

    def save_new(self, form, commit=True):
        lookup = {n: form.cleaned_data[n] for n in form._meta.fields
                  if n in form.cleaned_data and n != self.fk.name}
        existing = self.model.objects.filter(**{self.fk.name: self.instance}, **lookup).first()
        if existing is not None:
            return existing
        return super().save_new(form, commit=commit)


def _formset(model, fields, **widgets):
    return inlineformset_factory(
        Profile, model, form=StyledModelForm, formset=DedupInlineFormSet, fields=fields,
        extra=1, can_delete=True, widgets=widgets or None)


_area = lambda: forms.Textarea(attrs={'rows': 3})

EducationFormSet = _formset(Education, ('degree', 'major', 'institute', 'country', 'year'))
ExperienceFormSet = _formset(
    Experience, ('position', 'organization', 'start_year', 'end_year', 'description'),
    description=_area())
ResearchFormSet = _formset(ResearchActivity, ('title', 'description'), description=_area())
MembershipFormSet = _formset(ProfessionalMembership, ('organization', 'role', 'year'))
PublicationFormSet = _formset(
    Publication, ('title', 'authors', 'journal', 'year', 'link'))
AwardFormSet = _formset(Award, ('title', 'organization', 'year'))

# (heading, form prefix, formset class)
PROFILE_SECTIONS = [
    ('Education', 'edu', EducationFormSet),
    ('Experience', 'exp', ExperienceFormSet),
    ('Research Activities', 'res', ResearchFormSet),
    ('Membership', 'mem', MembershipFormSet),
    ('Publications', 'pub', PublicationFormSet),
    ('Awards', 'awd', AwardFormSet),
]
