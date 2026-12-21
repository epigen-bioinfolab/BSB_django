from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import (AccountSettingsForm, PROFILE_SECTIONS, ProfileForm,
                    SignUpForm)
from .models import MemberCategory, Post, Profile

SIGNIN = 'core:signin'


def home(request):
    return render(request, 'core/index.html', {
        'latest_news': Post.objects.published()[:3],
    })


def contact(request):
    if request.method == 'POST':
        # TODO: save to a model or send_mail() using
        # request.POST['name'], ['email'], ['subject'], ['message']
        return redirect('core:thank_you')
    return render(request, 'core/contact.html')


# ------------------------------------------------------------------- accounts
def signup(request):
    if request.user.is_authenticated:
        return redirect('core:home')
    if request.method == 'POST':
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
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
def members(request, category):
    cat = get_object_or_404(MemberCategory, slug=category, is_active=True)
    profiles = (Profile.objects
                .filter(category=cat, status=Profile.APPROVED)
                .select_related('user'))
    return render(request, 'core/team.html', {
        'title': cat.name,
        'description': cat.description or f'Our {cat.name.lower()}s.',
        'category': cat,
        'members': profiles,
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
