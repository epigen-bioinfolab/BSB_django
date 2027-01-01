import logging

from .models import Project
from datetime import timedelta

from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.http import Http404
from django.utils import timezone
from .models import (Activity, GalleryPhoto, PasswordResetCode, make_signup_code,
                     normalize_code)
import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import captcha
from .forms import (AccountSettingsForm, ContactForm, MembershipApplicationForm,
                    PROFILE_SECTIONS, ProfileForm, SignUpForm, SubscribeForm)
from .membership import fill_profile_from_application
from .models import (CommitteeMember, Event, MemberCategory, MembershipApplication,
                     Post, Profile, SitePublication, Subscriber)

SIGNIN = 'core:signin'


def home(request):
    return render(request, 'core/index.html', {
        'latest_news': Post.objects.published()[:3],
    })


def contact(request):
    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            if not form.cleaned_data.get('website'):   # filled-in trap = spam bot
                form.save()
            return redirect('core:thank_you')
    else:
        form = ContactForm()
    return render(request, 'core/contact.html', {'form': form})


@require_POST
def subscribe(request):
    """Newsletter box in the footer."""
    nxt = request.POST.get('next', '').split('#')[0]
    if not url_has_allowed_host_and_scheme(
            nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = reverse('core:home')
    form = SubscribeForm(request.POST)
    if form.is_valid():
        if not request.POST.get('website'):           # trap for spam bots
            Subscriber.objects.update_or_create(
                email=form.cleaned_data['email'].lower(),
                defaults={'is_active': True})
        messages.success(request, 'Thank you for subscribing!')
    else:
        messages.error(request, 'Please enter a valid email address.')
    return redirect(f'{nxt}#newsletter')


# ------------------------------------------------------------------- accounts
def signup(request):
    if request.user.is_authenticated:
        return redirect('core:home')
    if request.method == 'POST':
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            if form.application:
                fill_profile_from_application(form.application, user)
            else:
                Profile.objects.get_or_create(user=user)
            login(request, user)
            return redirect('core:my_profile')
    else:
        form = SignUpForm()
    return render(request, 'core/signup.html', {'form': form})


def _own_profile(user):
    """Every account gets a profile, including ones made before profiles existed."""
    profile, _ = Profile.objects.get_or_create(user=user)
    profile.user = user
    wanted = profile.wanted_handle()
    if not profile.handle or (wanted and profile.handle != wanted):
        profile.save()          # the address always follows the username
    return profile


@login_required(login_url=SIGNIN)
def account_settings(request):
    if request.method == 'POST':
        form = AccountSettingsForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            return redirect(reverse('core:settings') + '?saved=1')
    else:
        form = AccountSettingsForm(instance=request.user)
    return render(request, 'core/settings.html', {
        'form': form,
        'saved': 'saved' in request.GET,
        'password_changed': 'password_changed' in request.GET,
        'profile_url': (_own_profile(request.user).get_absolute_url()
                        if 'saved' in request.GET else None),
    })


class PasswordChange(PasswordChangeView):
    def get_success_url(self):
        return reverse('core:settings') + '?password_changed=1'


# ------------------------------------------------------------------- profiles
def profile_detail(request, handle):
    profile = get_object_or_404(
        Profile.objects.select_related('user', 'category'), handle=handle.lower())
    is_owner = request.user.is_authenticated and profile.user_id == request.user.pk
    if profile.status != Profile.APPROVED and not (is_owner or request.user.is_staff):
        raise Http404('Profile not available')
    return render(request, 'core/profile.html', {
        'profile': profile,
        'is_owner': is_owner,
        'education': profile.education_set.all(),
        'experience': profile.experience_set.all(),
        'research': profile.researchactivity_set.all(),
        'memberships': profile.professionalmembership_set.all(),
        'publications': profile.publication_set.all(),
        'awards': profile.award_set.all(),
    })


def profile_by_id(request, pk):
    """Old /profile/<number>/ links keep working and forward to the address."""
    profile = get_object_or_404(Profile, pk=pk)
    if not profile.handle:
        profile.save()
    return redirect(profile.get_absolute_url())


@login_required(login_url=SIGNIN)
def my_profile(request):
    return redirect(_own_profile(request.user).get_absolute_url())


@login_required(login_url=SIGNIN)
def profile_edit(request):
    profile = _own_profile(request.user)
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        formsets = [(title, FormSet(request.POST, instance=profile, prefix=prefix))
                    for title, prefix, FormSet in PROFILE_SECTIONS]
        if form.is_valid() and all(fs.is_valid() for _, fs in formsets):
            form.save()
            for _, fs in formsets:
                fs.save()
            return redirect(reverse('core:profile_edit') + '?saved=1')
    else:
        form = ProfileForm(instance=profile)
        formsets = [(title, FormSet(instance=profile, prefix=prefix))
                    for title, prefix, FormSet in PROFILE_SECTIONS]
    return render(request, 'core/profile_edit.html', {
        'profile': profile,
        'form': form,
        'formsets': formsets,
        'saved': 'saved' in request.GET,
        'errors': request.method == 'POST',   # only reached on POST when something was invalid
    })


# -------------------------------------------------------------------- members
def _committee(group):
    return (CommitteeMember.objects.filter(group=group, is_active=True)
            .select_related('user').order_by('order', 'id'))


def about(request):
    return render(request, 'core/about.html', {
        'founders': _committee(CommitteeMember.FOUNDING),
    })


MEMBERS_PER_PAGE = 50


def members(request, category):
    cat = get_object_or_404(MemberCategory, slug=category, is_active=True)
    context = {
        'title': cat.name,
        'description': cat.description,
        'category': cat,
    }
    if cat.static_group == MemberCategory.STATIC_FOUNDING:
        context['entries'] = _committee(CommitteeMember.FOUNDING)
    elif cat.static_group == MemberCategory.STATIC_EXECUTIVE:
        context['entries'] = _committee(CommitteeMember.EXECUTIVE)
    elif cat.static_group == MemberCategory.STATIC_REPS:
        context['tables'] = [('', _committee(CommitteeMember.REPRESENTATIVE))]
        context['column'] = 'Institution'
    elif cat.static_group == MemberCategory.STATIC_WINGS:
        context['tables'] = [(label, _committee(key)) for key, label in CommitteeMember.WINGS]
        context['column'] = 'Designation'
    else:
        profiles = (Profile.objects
                    .filter(category=cat, status=Profile.APPROVED)
                    .select_related('user'))
        q = request.GET.get('q', '').strip()
        for word in q.split()[:8]:              # every word must match somewhere
            profiles = profiles.filter(
                Q(full_name__icontains=word) | Q(user__username__icontains=word)
                | Q(designation__icontains=word) | Q(committee_role__icontains=word)
                | Q(department__icontains=word) | Q(institution__icontains=word)
                | Q(research_interests__icontains=word))
        paginator = Paginator(profiles, MEMBERS_PER_PAGE)
        page_obj = paginator.get_page(request.GET.get('page'))
        params = request.GET.copy()
        params.pop('page', None)
        context.update({
            'members': page_obj,
            'page_obj': page_obj,
            'page_range': paginator.get_elided_page_range(
                page_obj.number, on_each_side=1, on_ends=1),
            'total': paginator.count,
            'q': q,
            'extra_query': f'&{params.urlencode()}' if params else '',
        })
    return render(request, 'core/team.html', context)


# ------------------------------------------------------- membership application
def apply_captcha(request):
    """The picture. Every request makes a new code and remembers it for this visitor."""
    code = captcha.new_code()
    request.session['apply_captcha'] = code
    response = HttpResponse(captcha.make_png(code), content_type='image/png')
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    return response


def apply(request):
    posting = request.method == 'POST'
    form = MembershipApplicationForm(
        request.POST if posting else None,
        request.FILES if posting else None,
        expected_answer=request.session.get('apply_captcha') if posting else None)
    if posting and form.is_valid():
        if not form.cleaned_data.get('website'):          # filled-in trap = spam bot
            form.save()
        request.session.pop('apply_captcha', None)
        return redirect('core:apply_done')
    return render(request, 'core/apply.html', {
        'form': form,
        'types': [(value, label, MembershipApplication.FEES[value])
                  for value, label in MembershipApplication.TYPE_CHOICES],
        'selected_type': form['membership_type'].value() or '',
        'payment_info': getattr(settings, 'MEMBERSHIP_PAYMENT_INFO', []),
    })


# ----------------------------------------------------------------------- news
NEWS_PER_PAGE = 6


def _news_categories():
    """Distinct category names used by published posts, for the sidebar."""
    return (Post.objects.published().exclude(category='')
            .order_by('category').values_list('category', flat=True).distinct())


def news_list(request):
    posts = Post.objects.published()
    q = request.GET.get('q', '').strip()
    category = request.GET.get('category', '').strip()
    if q:
        posts = posts.filter(
            Q(title__icontains=q) | Q(summary__icontains=q) | Q(body__icontains=q))
    if category:
        posts = posts.filter(category__iexact=category)

    paginator = Paginator(posts, NEWS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get('page'))
    page_range = paginator.get_elided_page_range(
        page_obj.number, on_each_side=1, on_ends=1)

    # keep ?q= and ?category= in the pagination links
    params = request.GET.copy()
    params.pop('page', None)
    extra_query = f'&{params.urlencode()}' if params else ''

    return render(request, 'core/news.html', {
        'page_obj': page_obj,
        'page_range': page_range,
        'q': q,
        'category': category,
        'extra_query': extra_query,
    })


def news_detail(request, slug):
    published = Post.objects.published()
    post = get_object_or_404(published, slug=slug)

    older = published.filter(published_at__lt=post.published_at)
    newer = published.filter(published_at__gt=post.published_at)

    # Suggested: the two posts published just before this one.
    suggested = list(older.order_by('-published_at')[:2])
    if len(suggested) < 2:  # oldest post: top up with the newest others
        skip = [post.pk] + [p.pk for p in suggested]
        suggested += list(published.exclude(pk__in=skip)[:2 - len(suggested)])

    return render(request, 'core/news_detail.html', {
        'post': post,
        'suggested': suggested,
        'categories': _news_categories(),
        'older_post': older.order_by('-published_at').first(),
        'newer_post': newer.order_by('published_at').first(),
    })


# --------------------------------------------------------------- publications
PUBLICATIONS_PER_PAGE = 9


def publication_list(request, category=None):
    plurals = SitePublication.CATEGORY_PLURALS
    if category is not None and category not in plurals:
        raise Http404
    items = SitePublication.objects.published()
    if category:
        items = items.filter(category=category)
    q = request.GET.get('q', '').strip()
    if q:
        items = items.filter(
            Q(title__icontains=q) | Q(summary__icontains=q) | Q(body__icontains=q))

    paginator = Paginator(items, PUBLICATIONS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get('page'))
    page_range = paginator.get_elided_page_range(
        page_obj.number, on_each_side=1, on_ends=1)
    params = request.GET.copy()
    params.pop('page', None)
    extra_query = f'&{params.urlencode()}' if params else ''

    return render(request, 'core/publications.html', {
        'page_obj': page_obj,
        'page_range': page_range,
        'q': q,
        'category': category,
        'heading': plurals.get(category, 'Publications'),
        'tabs': [(slug, label) for slug, label in plurals.items()],
        'extra_query': extra_query,
    })


def publication_detail(request, slug):
    published = SitePublication.objects.published()
    item = get_object_or_404(published, slug=slug)
    related = published.filter(category=item.category).exclude(pk=item.pk)[:3]
    return render(request, 'core/publication_detail.html', {
        'item': item,
        'related': related,
        'category_plural': SitePublication.CATEGORY_PLURALS[item.category],
    })


# --------------------------------------------------------------------- events
EVENTS_PER_PAGE = 9


def event_list(request, category=None):
    plurals = Event.CATEGORY_PLURALS
    if category is not None and category not in plurals:
        raise Http404
    when = 'past' if request.GET.get('when') == 'past' else 'upcoming'

    base = Event.objects.published()
    if category:
        base = base.filter(category=category)
    q = request.GET.get('q', '').strip()
    if q:
        base = base.filter(Q(title__icontains=q) | Q(summary__icontains=q)
                           | Q(body__icontains=q) | Q(venue__icontains=q))
    upcoming_count = base.upcoming().count()
    past_count = base.past().count()
    if when == 'past':
        items = base.past().order_by('-starts_at')
    else:
        items = base.upcoming().order_by('starts_at')

    paginator = Paginator(items, EVENTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get('page'))
    page_range = paginator.get_elided_page_range(
        page_obj.number, on_each_side=1, on_ends=1)
    params = request.GET.copy()
    params.pop('page', None)
    extra_query = f'&{params.urlencode()}' if params else ''
    tab_params = request.GET.copy()
    tab_params.pop('page', None)
    tab_params.pop('when', None)
    tab_query = f'&{tab_params.urlencode()}' if tab_params else ''

    return render(request, 'core/events.html', {
        'page_obj': page_obj,
        'page_range': page_range,
        'category': category,
        'heading': plurals.get(category, 'Events'),
        'tabs': list(plurals.items()),
        'when': when,
        'q': q,
        'upcoming_count': upcoming_count,
        'past_count': past_count,
        'extra_query': extra_query,
        'tab_query': tab_query,
    })


def event_detail(request, slug):
    event = get_object_or_404(Event.objects.published(), slug=slug)
    upcoming = event.is_upcoming
    has_link = bool(event.meeting_link) and upcoming
    show_link = has_link and (not event.link_members_only or request.user.is_authenticated)
    return render(request, 'core/event_detail.html', {
        'event': event,
        'upcoming': upcoming,
        'show_meeting_link': show_link,
        'meeting_link_locked': has_link and not show_link,
        'category_plural': Event.CATEGORY_PLURALS[event.category],
        'others': (Event.objects.upcoming().filter(category=event.category)
                   .exclude(pk=event.pk).order_by('starts_at')[:3]),
    })


# ------------------------------------------------------- activities and gallery
def activity_list(request, category):
    titles = dict(Activity.CATEGORY_CHOICES)
    if category not in titles:
        raise Http404
    page = Paginator(Activity.objects.published().filter(category=category), 9)
    return render(request, 'core/activity_list.html', {
        'title': titles[category], 'page_obj': page.get_page(request.GET.get('page'))})


def activity_detail(request, slug):
    item = get_object_or_404(Activity.objects.published(), slug=slug)
    return render(request, 'core/activity_detail.html', {'item': item})


def gallery(request):
    page = Paginator(GalleryPhoto.objects.filter(is_published=True), 24)
    return render(request, 'core/gallery.html', {
        'page_obj': page.get_page(request.GET.get('page'))})


# ------------------------------------------------------------- forgot password
CODE_MINUTES, CODE_TRIES = 15, 5


def _send_reset_code(user):
    """Email a new code, at most once a minute. Errors are logged, not shown,
    so the page never reveals whether an account exists."""
    now = timezone.now()
    old = PasswordResetCode.objects.filter(user=user).first()
    if old and now - old.created_at < timedelta(seconds=60):
        return
    code = make_signup_code()[4:]
    PasswordResetCode.objects.update_or_create(user=user, defaults={
        'code_hash': make_password(normalize_code(code)), 'created_at': now, 'attempts': 0})
    try:
        send_mail('Your BSB password reset code',
                  f'Hello {user.get_username()},\n\nYour password reset code is: {code}\n\n'
                  f'It works once and expires in {CODE_MINUTES} minutes. If you did not ask '
                  'for it, ignore this email.\n', None, [user.email])
    except Exception:
        logging.getLogger(__name__).exception('Could not send password reset email')


def forgot_password(request):
    if request.method == 'POST':
        # signed-in members can only send to their own address
        if request.user.is_authenticated:
            email = request.user.email
        else:
            email = request.POST.get('email', '').strip()
        user = User.objects.filter(email__iexact=email, is_active=True).first() if email else None
        if user:
            _send_reset_code(user)
        request.session['reset_email'] = email
        return redirect('core:reset_password')
    return render(request, 'core/forgot_password.html')


def reset_password(request):
    email = request.session.get('reset_email', '')
    error, errors = '', []
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        row = PasswordResetCode.objects.filter(
            user__email__iexact=email, user__is_active=True,
            created_at__gte=timezone.now() - timedelta(minutes=CODE_MINUTES),
            attempts__lt=CODE_TRIES).select_related('user').first() if email else None
        if row and check_password(normalize_code(request.POST.get('code')), row.code_hash):
            password = request.POST.get('password1', '')
            if password != request.POST.get('password2'):
                error = 'The two passwords do not match.'
            else:
                try:
                    validate_password(password, row.user)
                except ValidationError as exc:
                    errors = exc.messages
                else:
                    row.user.set_password(password)
                    row.user.save()
                    row.delete()
                    request.session.pop('reset_email', None)
                    if request.user.is_authenticated:
                        update_session_auth_hash(request, row.user)
                        return redirect(reverse('core:settings') + '?password_changed=1')
                    return redirect(reverse('core:signin') + '?reset=1')
        else:
            if row:
                row.attempts += 1
                row.save(update_fields=['attempts'])
            error = 'That code is wrong or has expired. You can request a new one.'
    return render(request, 'core/reset_password.html', {
        'email': email, 'error': error, 'errors': errors})


# ------------------------------------------------------------ activity projects
def activities(request):
    return render(request, 'core/activities.html', {
        'projects': Project.objects.filter(is_published=True)})


def project_detail(request, slug):
    project = get_object_or_404(Project, slug=slug, is_published=True)
    others = Project.objects.filter(is_published=True).exclude(pk=project.pk)
    return render(request, 'core/project_detail.html', {'project': project, 'others': others})
