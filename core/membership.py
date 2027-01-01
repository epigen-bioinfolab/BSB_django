"""Membership approval: the sign-up code, the email, and filling the new member's profile."""
from django.core import mail
from django.core.mail import send_mail
from django.urls import reverse

from .models import Education, MemberCategory, MembershipApplication, Profile


def approval_email_text(app, signup_url):
    return (
        f'Dear {app.full_name},\n\n'
        'Your application to join the Bangladesh Society for Bioinformatics has been approved.\n\n'
        'To create your account, open the page below and enter this email address '
        'together with your sign-up code:\n\n'
        f'  Page: {signup_url}\n'
        f'  Sign-up code: {app.signup_code}\n\n'
        'The code can be used once. If you did not apply, please ignore this email.\n\n'
        'Bangladesh Society for Bioinformatics\n'
    )


SENT, NOT_CONFIGURED, FAILED = 'sent', 'not_configured', 'failed'


def email_is_configured():
    """False while the site only prints emails in the server log (no SMTP set up)."""
    backend = type(mail.mailers.default)
    return not backend.__module__.endswith(('.console', '.dummy', '.filebased'))


def send_signup_code(app, request):
    """Email the code. Returns (status, detail): SENT, NOT_CONFIGURED or FAILED."""
    signup_url = request.build_absolute_uri(reverse('core:signup'))
    try:
        send_mail(
            'Your BSB membership has been approved',
            approval_email_text(app, signup_url),
            None,                       # DEFAULT_FROM_EMAIL
            [app.email],
        )
    except Exception as exc:            # wrong password, blocked port, server down ...
        return FAILED, f'{type(exc).__name__}: {exc}'[:200]
    if not email_is_configured():
        return NOT_CONFIGURED, ''       # it only went to the server log
    return SENT, ''


def fill_profile_from_application(app, user):
    """Create the member's profile from their application, and use up the code."""
    profile, _ = Profile.objects.get_or_create(user=user)
    profile.full_name = app.full_name
    profile.designation = app.designation
    profile.institution = app.organization
    profile.department = app.department
    profile.phone = app.phone
    profile.status = Profile.APPROVED          # already vetted when the application was approved
    slug = MembershipApplication.CATEGORY_SLUGS.get(app.membership_type)
    profile.category = MemberCategory.objects.filter(slug=slug).first()
    profile.save()
    if app.institution and not profile.education_set.exists():
        Education.objects.create(
            profile=profile, degree=app.get_degree_display(), institute=', '.join(
                filter(None, [app.education_department, app.institution])))
    app.user = user
    app.save(update_fields=['user'])
    return profile
