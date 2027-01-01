import re

from django import forms
from django.contrib.auth.forms import (AuthenticationForm, PasswordChangeForm,
                                       UserCreationForm)
from django.contrib.auth.models import User
from django.forms import BaseInlineFormSet, inlineformset_factory

from .models import (Award, ContactMessage, Education, Experience, MembershipApplication,
                     Profile, ProfessionalMembership, Publication, ResearchActivity,
                     HANDLE_RE)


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
    """Only people whose membership application was approved can sign up: they need
    the email address they applied with and the one-time code we emailed them."""
    email = forms.EmailField(required=True)
    approval_code = forms.CharField(max_length=30)
    field_order = ['approval_code', 'email', 'username', 'password1', 'password2']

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
            'approval_code': 'e.g. BSB-K7MQ-4XRD',
        }
        self.application = None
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

    def clean(self):
        cleaned = super().clean()
        email, code = cleaned.get('email'), cleaned.get('approval_code')
        if email and code:
            app = (MembershipApplication.objects
                   .filter(email__iexact=email, status=MembershipApplication.APPROVED,
                           user__isnull=True).first())
            if app is None or not app.code_matches(code):
                self.add_error(
                    'approval_code',
                    'This code does not match that email address, or it has already been '
                    'used. Please use the email you applied with.')
            else:
                self.application = app
        return cleaned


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


# ------------------------------------------------------- contact and newsletter
class ContactForm(forms.ModelForm):
    """The Contact form. "website" is a hidden trap for spam bots: people never
    see it, so a filled-in value means a bot and the message is dropped."""
    website = forms.CharField(required=False)

    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message']


class SubscribeForm(forms.Form):
    email = forms.EmailField(max_length=254)


# --------------------------------------------------------- membership application
class MembershipApplicationForm(forms.ModelForm):
    """The "Apply for membership" form. Sections are listed in `sections` so the
    template can draw them in order."""
    captcha_answer = forms.CharField(label='Verification', max_length=12)
    website = forms.CharField(required=False)       # spam-bot trap, hidden

    sections = [
        ('Applicant Information', ['full_name', 'phone', 'email']),
        ('Current Address', ['address_line1', 'address_line2', 'city',
                             'zip_code', 'state', 'country']),
        ('Affiliation', ['department', 'organization', 'designation']),
        ('Education Information', ['education_department', 'institution', 'degree',
                                  'student_id_card']),
        ('Work Address (optional)', ['work_phone', 'work_email', 'work_city',
                                     'work_zip_code', 'work_state', 'work_country']),
        ('Payment', ['payment_trx_id', 'payment_proof']),
    ]

    class Meta:
        model = MembershipApplication
        fields = ['membership_type', 'full_name', 'phone', 'email',
                  'address_line1', 'address_line2', 'city', 'zip_code', 'state', 'country',
                  'department', 'organization', 'designation',
                  'education_department', 'institution', 'degree', 'student_id_card',
                  'work_phone', 'work_email', 'work_city', 'work_zip_code',
                  'work_state', 'work_country',
                  'payment_trx_id', 'payment_proof']
        widgets = {'membership_type': forms.RadioSelect}

    LABELS = {
        'full_name': 'Full name', 'phone': 'Phone number', 'email': 'Email',
        'address_line1': 'Address line 1', 'address_line2': 'Address line 2',
        'city': 'City', 'zip_code': 'ZIP code', 'state': 'Division / State',
        'country': 'Country', 'organization': 'Institution',
        'department': 'Department / Division',
        'education_department': 'Department / Division',
        'student_id_card': 'Student ID card (image or PDF)', 'designation': 'Designation',
        'institution': 'Institution', 'degree': 'Highest degree',
        'work_phone': 'Phone', 'work_email': 'Email', 'work_city': 'City',
        'work_zip_code': 'ZIP code', 'work_state': 'Division / State',
        'work_country': 'Country',
        'payment_trx_id': 'Payment transaction ID',
        'payment_proof': 'Proof of payment (screenshot or PDF)',
    }

    def __init__(self, *args, expected_answer=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.expected_answer = expected_answer
        self.fields['membership_type'].choices = MembershipApplication.TYPE_CHOICES
        for name, field in self.fields.items():
            if name in ('membership_type', 'website'):
                continue
            if name in self.LABELS:
                field.label = self.LABELS[name]
            css = 'pf-input'
            if isinstance(field.widget, (forms.FileInput, forms.ClearableFileInput)):
                css = ''
            else:
                field.widget.attrs.setdefault('placeholder', field.label)
            field.widget.attrs['class'] = css
        self.fields['email'].help_text = (
            'Use an email you check often: your sign-up code is sent here.')
        self.fields['captcha_answer'].widget.attrs.update(
            {'class': 'pf-input', 'placeholder': 'Type the letters', 'autocomplete': 'off',
             'autocapitalize': 'characters', 'spellcheck': 'false'})
        self.fields['payment_proof'].widget.attrs['accept'] = 'image/*,.pdf'
        self.fields['student_id_card'].widget.attrs['accept'] = 'image/*,.pdf'
        self.fields['department'].required = True
        self.fields['education_department'].required = True

    def clean_student_id_card(self):
        return self._check_upload('student_id_card')

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('membership_type') != MembershipApplication.STUDENT:
            cleaned['student_id_card'] = None      # only students send one
        elif not cleaned.get('student_id_card') and 'student_id_card' not in self.errors:
            self.add_error('student_id_card', 'Please upload your student ID card.')
        return cleaned

    def section_fields(self):
        return [(title, [self[n] for n in names]) for title, names in self.sections]

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                'An account with this email already exists. Please sign in instead.')
        open_ones = MembershipApplication.objects.filter(
            email__iexact=email,
            status__in=[MembershipApplication.PENDING, MembershipApplication.APPROVED])
        if open_ones.exists():
            raise forms.ValidationError(
                'An application with this email is already on file. '
                'Please wait for our email, or contact us.')
        return email

    def clean_captcha_answer(self):
        value = self.cleaned_data['captcha_answer'].strip().replace(' ', '').upper()
        if not self.expected_answer or value != self.expected_answer.upper():
            raise forms.ValidationError(
                'That does not match the picture. A new picture has been made, please try again.')
        return value

    def clean_payment_proof(self):
        return self._check_upload('payment_proof')

    def _check_upload(self, name):
        f = self.cleaned_data.get(name)
        if f:
            if f.size > 5 * 1024 * 1024:
                raise forms.ValidationError('Please upload a file under 5 MB.')
            if not f.name.lower().endswith(('.jpg', '.jpeg', '.png', '.webp', '.pdf')):
                raise forms.ValidationError('Please upload an image (JPG, PNG) or a PDF.')
        return f
