import re

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


# Profile address ("handle"): 3-30 lowercase letters, numbers, - or _, not only digits.
HANDLE_RE = r'^(?=.*[a-z_-])[a-z0-9][a-z0-9_-]{2,29}$'
handle_validator = RegexValidator(
    HANDLE_RE,
    'Use 3 to 30 lowercase letters, numbers, hyphens or underscores (not only numbers).')


def make_handle(base, exclude_pk=None):
    """Build a free, valid profile address from a username or name."""
    base = re.sub(r'[^a-z0-9_-]', '', slugify(base or '').lower()).lstrip('-_')[:30]
    if len(base) < 3:
        base = (base + 'member')[:30]
    if not re.search(r'[a-z_-]', base):
        base = ('user-' + base)[:30]
    taken = Profile.objects.exclude(pk=exclude_pk) if exclude_pk else Profile.objects.all()
    handle, n = base, 1
    while taken.filter(handle=handle).exists():
        n += 1
        suffix = f'-{n}'
        handle = base[:30 - len(suffix)] + suffix
    return handle


class MemberCategory(models.Model):
    """Editable from the admin, so categories can be added, renamed,
    reordered or hidden without touching the code."""
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(
        max_length=80, unique=True,
        help_text='Used in the web address, e.g. "life" gives /members/life/. '
                  'Changing it later breaks old links.')
    description = models.CharField(max_length=255, blank=True)
    order = models.PositiveSmallIntegerField(
        default=0, help_text='Lower numbers appear first in the menu.')
    is_active = models.BooleanField(
        default=True, help_text='Untick to hide the category from the site.')

    class Meta:
        ordering = ['order', 'name']
        verbose_name_plural = 'member categories'

    def __str__(self):
        return self.name


class Profile(models.Model):
    PENDING, APPROVED, REJECTED = 'pending', 'approved', 'rejected'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (APPROVED, 'Approved'),
        (REJECTED, 'Rejected'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    category = models.ForeignKey(
        MemberCategory, on_delete=models.PROTECT, null=True, blank=True,
        related_name='profiles',
        help_text='Set by an admin. Members cannot change this themselves.')
    status = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default=PENDING,
        help_text='Only approved members appear on the public pages.')

    handle = models.SlugField(
        'profile address', max_length=30, unique=True, null=True, blank=True,
        validators=[handle_validator], editable=False,
        error_messages={'unique': 'This address is already taken.'},
        help_text='Always the same as the username (in lowercase). '
                  'It updates by itself when the username changes.')
    full_name = models.CharField(max_length=120, blank=True)
    designation = models.CharField(max_length=120, blank=True)
    department = models.CharField(max_length=160, blank=True)
    institution = models.CharField(max_length=160, blank=True)
    bio = models.TextField('short biography', blank=True)
    research_interests = models.CharField(
        max_length=255, blank=True,
        help_text='Comma-separated keywords, e.g. genomics, machine learning')
    photo = models.ImageField(upload_to='members/', blank=True)

    # Contact / links
    website = models.URLField(blank=True)
    orcid = models.CharField(
        'ORCID iD', max_length=19, blank=True, help_text='e.g. 0000-0002-1825-0097')
    google_scholar = models.URLField('Google Scholar link', blank=True)

    # Private by default
    phone = models.CharField(max_length=30, blank=True)
    show_email = models.BooleanField(
        default=False, help_text='Show the email address on the public page.')
    show_phone = models.BooleanField(
        default=False, help_text='Show the phone number on the public page.')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['full_name', 'user__username']

    def __str__(self):
        return self.display_name

    def wanted_handle(self):
        """The profile address is the username in lowercase. It is None only for
        an old, unusual username (dots, too short...) that cannot be a web address;
        that person is asked to pick a valid one in Settings."""
        name = self.user.get_username().lower()
        return name if re.match(HANDLE_RE, name) else None

    def save(self, *args, **kwargs):
        wanted = self.wanted_handle()
        if wanted:
            self.handle = wanted
        elif not self.handle:       # old unusual username: keep a working address
            self.handle = make_handle(self.user.get_username(), self.pk)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        if self.handle:
            return reverse('core:profile', args=[self.handle])
        return reverse('core:profile_by_id', args=[self.pk])

    @property
    def display_name(self):
        return self.full_name or self.user.get_username()

    @property
    def photo_url(self):
        if self.photo:
            return self.photo.url
        return static('img/team/1.png')

    @property
    def interests(self):
        return [x.strip() for x in self.research_interests.split(',') if x.strip()]


class _ProfileSection(models.Model):
    """Base for the repeatable sections of a member's profile."""
    profile = models.ForeignKey(
        Profile, on_delete=models.CASCADE, related_name='%(class)s_set')

    class Meta:
        abstract = True


class Education(_ProfileSection):
    degree = models.CharField(max_length=80, help_text='e.g. Ph.D., Masters, Bachelor')
    major = models.CharField('group / major subject', max_length=120, blank=True)
    institute = models.CharField('board / institute', max_length=160)
    country = models.CharField(max_length=80, blank=True)
    year = models.PositiveSmallIntegerField('passing year', null=True, blank=True)

    class Meta:
        ordering = ['-year', 'id']
        verbose_name_plural = 'education'


class Experience(_ProfileSection):
    position = models.CharField(max_length=120)
    organization = models.CharField(max_length=160)
    start_year = models.PositiveSmallIntegerField(null=True, blank=True)
    end_year = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text='Leave empty if you still work here.')
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['-start_year', 'id']


class ResearchActivity(_ProfileSection):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['id']
        verbose_name_plural = 'research activities'


class ProfessionalMembership(_ProfileSection):
    organization = models.CharField(max_length=160)
    role = models.CharField('membership type / role', max_length=120, blank=True)
    year = models.PositiveSmallIntegerField('since', null=True, blank=True)

    class Meta:
        ordering = ['-year', 'id']


class Publication(_ProfileSection):
    title = models.CharField(max_length=300)
    authors = models.CharField(max_length=300, blank=True)
    journal = models.CharField('journal / conference', max_length=200, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    link = models.URLField('link / DOI URL', blank=True)

    class Meta:
        ordering = ['-year', 'id']


class Award(_ProfileSection):
    title = models.CharField(max_length=200)
    organization = models.CharField('awarded by', max_length=160, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['-year', 'id']


class PostQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True, published_at__lte=timezone.now())


class Post(models.Model):
    """A news article."""
    title = models.CharField(max_length=200)
    slug = models.SlugField(
        max_length=200, unique=True,
        help_text='Used in the web address, e.g. "my-post" gives /news/my-post/.')
    category = models.CharField(max_length=60, blank=True)
    summary = models.CharField(
        max_length=300, blank=True, help_text='Short text shown on the news list.')
    body = models.TextField()
    image = models.ImageField(upload_to='news/', blank=True)
    published_at = models.DateTimeField(
        default=timezone.now,
        help_text='Set a future date to schedule the post.')
    is_published = models.BooleanField(default=True)

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ['-published_at']

    def __str__(self):
        return self.title

    @property
    def image_url(self):
        """Uploaded image, or a placeholder from static/ when none is set."""
        if self.image:
            return self.image.url
        return static('img/blog/1.jpg')


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def keep_handle_in_step_with_username(sender, instance, created, update_fields=None, **kwargs):
    """Whenever a username changes (Settings page, admin, shell) the profile
    address follows it."""
    if created or (update_fields is not None and 'username' not in update_fields):
        return
    profile = Profile.objects.filter(user=instance).first()
    if profile is None:
        return
    profile.user = instance
    wanted = profile.wanted_handle()
    if wanted and wanted != profile.handle:
        profile.save()
