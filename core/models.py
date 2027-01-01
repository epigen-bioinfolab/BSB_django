import os
import uuid
import re
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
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
    show_designation = models.BooleanField(
        default=False,
        help_text='Tick for committees: the page becomes a table of Name and Designation '
                  '(set each person\'s "Committee position" on their profile). '
                  'Unticked shows a simple list of names.')
    STATIC_NONE, STATIC_FOUNDING, STATIC_EXECUTIVE = '', 'founding', 'executive'
    STATIC_CHOICES = [
        (STATIC_NONE, 'Automatic: list the members whose profile is in this category'),
        (STATIC_FOUNDING, 'Typed in: Founding members (cards with photos)'),
        (STATIC_EXECUTIVE, 'Typed in: Executive committee (Name and Designation table)'),
    ]
    STATIC_REPS, STATIC_WINGS = 'reps', 'wings'
    STATIC_CHOICES += [(STATIC_REPS, 'Typed in: Institutional representatives'),
                       (STATIC_WINGS, 'Typed in: Wings (five tables)')]
    static_group = models.CharField(
        'page content', max_length=10, choices=STATIC_CHOICES, blank=True, default='',
        help_text='"Typed in" pages show the entries you add under Founding members or '
                  'Executive committee in the admin, not member profiles.')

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
    committee_role = models.CharField(
        'committee position', max_length=120, blank=True,
        help_text='Set by an admin, e.g. President. Shown in the committee tables '
                  'instead of the personal designation.')
    display_order = models.PositiveSmallIntegerField(
        'list order', default=0,
        help_text='Set by an admin. Lower numbers come first in the member lists '
                  '(0 = sorted by name).')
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
        ordering = ['display_order', 'full_name', 'user__username']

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
    def list_designation(self):
        """What the committee tables show in the Designation column."""
        return self.committee_role or self.designation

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


# ------------------------------------------------------------------ publications
class SitePublication(models.Model):
    """A notice, annual report, newsletter or special publication shown on the
    Publication pages. (Not the same as Publication above, which is a line on a
    member's own profile.)"""
    NOTICE, ANNUAL_REPORT, NEWSLETTER, SPECIAL = (
        'notice', 'annual-report', 'newsletter', 'special-publication')
    CATEGORY_CHOICES = [
        (NOTICE, 'Notice'),
        (ANNUAL_REPORT, 'Annual Report'),
        (NEWSLETTER, 'Newsletter'),
        (SPECIAL, 'Special Publication'),
    ]
    # Plural names for page headings.
    CATEGORY_PLURALS = {
        NOTICE: 'Notices',
        ANNUAL_REPORT: 'Annual Reports',
        NEWSLETTER: 'Newsletters',
        SPECIAL: 'Special Publications',
    }

    title = models.CharField(max_length=200)
    slug = models.SlugField(
        max_length=200, unique=True,
        help_text='Used in the web address, e.g. "annual-report-2026" gives '
                  '/publications/annual-report-2026/.')
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    summary = models.CharField(
        max_length=300, blank=True, help_text='Short text shown on the list.')
    body = models.TextField(
        blank=True, help_text='Optional. The full text shown on the publication page.')
    file = models.FileField(
        upload_to='publications/', blank=True,
        help_text='Optional. A PDF or other file visitors can download.')
    cover = models.ImageField(
        upload_to='publications/covers/', blank=True,
        help_text='Optional cover or preview image.')
    published_at = models.DateTimeField(
        default=timezone.now,
        help_text='Set a future date to schedule the publication.')
    is_published = models.BooleanField(default=True)

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ['-published_at']
        verbose_name = 'publication'
        verbose_name_plural = 'publications'

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('core:publication_detail', args=[self.slug])

    @property
    def category_label(self):
        return self.get_category_display()

    @property
    def image_url(self):
        if self.cover:
            return self.cover.url
        return static('img/blog/1.jpg')


# ------------------------------------------------------------------------ events
class EventQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)

    def upcoming(self):
        """Not finished yet. With an end time, it must end in the future; without one,
        the event counts as running until the end of the day it starts on."""
        now = timezone.now()
        today_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        return self.published().filter(
            models.Q(ends_at__gte=now)
            | models.Q(ends_at__isnull=True, starts_at__gte=today_start))

    def past(self):
        upcoming_ids = self.upcoming().values('pk')
        return self.published().exclude(pk__in=upcoming_ids)


class Event(models.Model):
    SEMINAR, WORKSHOP, USER_GROUP, CONFERENCE = (
        'seminar', 'workshop', 'user-group-meeting', 'conference')
    CATEGORY_CHOICES = [
        (SEMINAR, 'Seminar'),
        (WORKSHOP, 'Workshop'),
        (USER_GROUP, 'User Group Meeting'),
        (CONFERENCE, 'Conference'),
    ]
    CATEGORY_PLURALS = {
        SEMINAR: 'Seminars',
        WORKSHOP: 'Workshops',
        USER_GROUP: 'User Group Meetings',
        CONFERENCE: 'Conferences',
    }
    IN_PERSON, ONLINE, HYBRID = 'in_person', 'online', 'hybrid'
    MODE_CHOICES = [
        (IN_PERSON, 'In person'),
        (ONLINE, 'Online (Zoom or similar)'),
        (HYBRID, 'In person and online'),
    ]

    title = models.CharField(max_length=200)
    slug = models.SlugField(
        max_length=200, unique=True,
        help_text='Used in the web address, e.g. "agm-2027" gives /events/agm-2027/.')
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=SEMINAR)
    mode = models.CharField(
        'how it is held', max_length=10, choices=MODE_CHOICES, default=IN_PERSON)
    summary = models.CharField(
        max_length=300, blank=True, help_text='Short text shown on the events list.')
    body = models.TextField(
        blank=True, help_text='Optional. The full description shown on the event page.')
    image = models.ImageField(upload_to='events/', blank=True)
    venue = models.CharField(max_length=200, blank=True)
    starts_at = models.DateTimeField(help_text='Date and time the event starts.')
    ends_at = models.DateTimeField(
        null=True, blank=True, help_text='Optional. Leave empty for a single-time event.')
    meeting_link = models.URLField(
        'online meeting link', blank=True,
        help_text='Zoom, Google Meet or Teams link. Shows a "Join online" button while '
                  'the event has not finished.')
    meeting_details = models.CharField(
        max_length=200, blank=True,
        help_text='Optional, shown next to the button, e.g. "Meeting ID 123 456 7890, passcode 2468".')
    link_members_only = models.BooleanField(
        'meeting link for signed-in members only', default=False,
        help_text='Tick so only people signed in to the site see the link and passcode.')
    registration_link = models.URLField(
        blank=True, help_text='Optional. Shows a "Register" button on the event page.')
    is_published = models.BooleanField(
        default=True, help_text='Untick to hide the event from the site.')

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ['-starts_at']

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.slug in dict(self.CATEGORY_CHOICES):
            raise ValidationError({'slug': f'"{self.slug}" is reserved for the {self.slug} '
                                           'menu page. Please use a different address.'})
        if self.ends_at and self.starts_at and self.ends_at < self.starts_at:
            raise ValidationError({'ends_at': 'The end must be after the start.'})

    def get_absolute_url(self):
        return reverse('core:event_detail', args=[self.slug])

    @property
    def image_url(self):
        if self.image:
            return self.image.url
        return static('img/activities/1.jpeg')

    @property
    def effective_end(self):
        """The end time, or the end of the start day when none was given."""
        if self.ends_at:
            return self.ends_at
        start = timezone.localtime(self.starts_at)
        return start.replace(hour=23, minute=59, second=59, microsecond=0)

    @property
    def is_upcoming(self):
        return self.effective_end >= timezone.now()

    @property
    def category_label(self):
        return self.get_category_display()

    @property
    def is_online(self):
        return self.mode in (self.ONLINE, self.HYBRID)

    @property
    def date_display(self):
        """e.g. "15 March 2027, 10:00 AM" or "15 March 2027 - 17 March 2027"."""
        start = timezone.localtime(self.starts_at)
        text = start.strftime('%d %B %Y').lstrip('0')
        if self.ends_at:
            end = timezone.localtime(self.ends_at)
            if end.date() != start.date():
                return f"{text} - {end.strftime('%d %B %Y').lstrip('0')}"
        has_time = not (start.hour == 0 and start.minute == 0)
        if has_time:
            text += ', ' + start.strftime('%I:%M %p').lstrip('0')
        return text


# ------------------------------------------------- typed-in committee pages
class CommitteeMember(models.Model):
    """One line on the Founding members or Executive committee page, typed in
    by an admin. The person does not need an account; if they have one, pick it
    and the name becomes a link to their profile."""
    FOUNDING, EXECUTIVE = 'founding', 'executive'
    REPRESENTATIVE = 'rep'
    WINGS = [('media', 'Media'), ('outreach', 'Outreach'), ('education', 'Education'),
             ('membership', 'Membership'), ('legal', 'Legal')]
    GROUP_CHOICES = [(FOUNDING, 'Founding member'), (EXECUTIVE, 'Executive committee'),
                     (REPRESENTATIVE, 'Institutional representative')] + WINGS

    group = models.CharField(max_length=10, choices=GROUP_CHOICES, db_index=True)
    name = models.CharField(max_length=160)
    designation = models.CharField(max_length=160, blank=True)
    institution = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='committee_entries', verbose_name='account (optional)',
        help_text='If this person has an account, choose their username: the name then '
                  'links to their profile. Leave empty otherwise.')
    photo = models.ImageField(
        upload_to='committee/', blank=True,
        help_text='Optional. A placeholder picture is shown until you add one.')
    order = models.PositiveIntegerField(
        default=0, help_text='Lower numbers come first. You can also drag rows in the list.')
    is_active = models.BooleanField(
        'shown', default=True, help_text='Untick to hide this person from the page.')

    class Meta:
        ordering = ['group', 'order', 'id']

    def __str__(self):
        return f'{self.name} ({self.designation})' if self.designation else self.name

    def save(self, *args, **kwargs):
        if self._state.adding and not self.order:         # new entries go to the end
            last = (CommitteeMember.objects.filter(group=self.group)
                    .aggregate(m=models.Max('order'))['m'] or 0)
            self.order = last + 1
        super().save(*args, **kwargs)

    @property
    def profile_url(self):
        """Link to the person's profile, only when it is public."""
        if not self.user_id:
            return ''
        profile = getattr(self.user, 'profile', None)
        if profile is not None and profile.status == Profile.APPROVED:
            return profile.get_absolute_url()
        return ''

    @property
    def photo_url(self):
        return self.photo.url if self.photo else static('img/team/placeholder.svg')


class _GroupManager(models.Manager):
    def __init__(self, group):
        super().__init__()
        self._group = group

    def get_queryset(self):
        return super().get_queryset().filter(group=self._group)


class FoundingMember(CommitteeMember):
    """Admin section "Founding members"."""
    objects = _GroupManager(CommitteeMember.FOUNDING)

    class Meta:
        proxy = True
        verbose_name = 'founding member'
        verbose_name_plural = 'founding members'

    def save(self, *args, **kwargs):
        self.group = CommitteeMember.FOUNDING
        super().save(*args, **kwargs)


class ExecutiveMember(CommitteeMember):
    """Admin section "Executive committee"."""
    objects = _GroupManager(CommitteeMember.EXECUTIVE)

    class Meta:
        proxy = True
        verbose_name = 'executive committee member'
        verbose_name_plural = 'executive committee'

    def save(self, *args, **kwargs):
        self.group = CommitteeMember.EXECUTIVE
        super().save(*args, **kwargs)


class InstitutionalRepresentative(CommitteeMember):
    objects = _GroupManager('rep')

    class Meta:
        proxy = True
        verbose_name = 'institutional representative'
        verbose_name_plural = 'institutional representatives'

    def save(self, *args, **kwargs):
        self.group = 'rep'
        super().save(*args, **kwargs)


class MediaWingMember(CommitteeMember):
    objects = _GroupManager('media')

    class Meta:
        proxy = True
        verbose_name = 'media wing member'
        verbose_name_plural = 'media wing'

    def save(self, *args, **kwargs):
        self.group = 'media'
        super().save(*args, **kwargs)


class OutreachWingMember(CommitteeMember):
    objects = _GroupManager('outreach')

    class Meta:
        proxy = True
        verbose_name = 'outreach wing member'
        verbose_name_plural = 'outreach wing'

    def save(self, *args, **kwargs):
        self.group = 'outreach'
        super().save(*args, **kwargs)


class EducationWingMember(CommitteeMember):
    objects = _GroupManager('education')

    class Meta:
        proxy = True
        verbose_name = 'education wing member'
        verbose_name_plural = 'education wing'

    def save(self, *args, **kwargs):
        self.group = 'education'
        super().save(*args, **kwargs)


class MembershipWingMember(CommitteeMember):
    objects = _GroupManager('membership')

    class Meta:
        proxy = True
        verbose_name = 'membership wing member'
        verbose_name_plural = 'membership wing'

    def save(self, *args, **kwargs):
        self.group = 'membership'
        super().save(*args, **kwargs)


class LegalWingMember(CommitteeMember):
    objects = _GroupManager('legal')

    class Meta:
        proxy = True
        verbose_name = 'legal wing member'
        verbose_name_plural = 'legal wing'

    def save(self, *args, **kwargs):
        self.group = 'legal'
        super().save(*args, **kwargs)


# ------------------------------------------------------ membership applications
SIGNUP_CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'      # no 0/O, 1/I/L


def make_signup_code():
    """Random one-time code such as BSB-K7MQ-4XRD."""
    chars = ''.join(secrets.choice(SIGNUP_CODE_ALPHABET) for _ in range(8))
    return f'BSB-{chars[:4]}-{chars[4:]}'


def normalize_code(value):
    return re.sub(r'[^A-Za-z0-9]', '', value or '').upper()


def student_card_path(instance, filename):
    """A random file name, so an ID card cannot be found by guessing."""
    return f'applications/student-ids/{uuid.uuid4().hex}{os.path.splitext(filename)[1].lower()}'


class MembershipApplication(models.Model):
    """The Apply for membership form. An admin approves it; approval creates a
    one-time sign-up code that is emailed to the applicant."""
    LIFE, GENERAL, STUDENT = 'life', 'general', 'student'
    TYPE_CHOICES = [
        (LIFE, 'Life Member'),
        (GENERAL, 'General Member (Professional)'),
        (STUDENT, 'General Member (Student)'),
    ]
    # Fees follow Article IV of the constitution. Edit here if the committee changes them.
    FEES = {
        LIFE: 'Tk. 5,000 (one time)',
        GENERAL: 'Tk. 1,000 per year (January to December)',
        STUDENT: 'Tk. 500 per year (January to December)',
    }
    # Which member category a new member is placed in (see Member categories in the admin).
    CATEGORY_SLUGS = {
        LIFE: 'life-member',
        GENERAL: 'general-member',
        STUDENT: 'general-member-student',
    }
    DEGREE_CHOICES = [
        ('Bachelor', 'Bachelor (B.Sc.)'),
        ('Masters', 'Masters (M.Sc.)'),
        ('M.Phil.', 'M.Phil.'),
        ('Ph.D.', 'Ph.D.'),
        ('Other', 'Other'),
    ]
    PENDING, APPROVED, REJECTED = 'pending', 'approved', 'rejected'
    STATUS_CHOICES = [(PENDING, 'Pending'), (APPROVED, 'Approved'), (REJECTED, 'Rejected')]

    membership_type = models.CharField(max_length=10, choices=TYPE_CHOICES)

    # Applicant
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=30)
    email = models.EmailField()

    # Current address
    address_line1 = models.CharField('address line 1', max_length=160)
    address_line2 = models.CharField('address line 2', max_length=160, blank=True)
    city = models.CharField(max_length=80)
    zip_code = models.CharField('ZIP code', max_length=20, blank=True)
    state = models.CharField('division / state', max_length=80, blank=True)
    country = models.CharField(max_length=80, default='Bangladesh')

    # Affiliation and education
    department = models.CharField('department / division', max_length=160, blank=True)
    organization = models.CharField('institution', max_length=160)
    designation = models.CharField(max_length=120)
    education_department = models.CharField(
        'department / division (education)', max_length=160, blank=True)
    institution = models.CharField(max_length=160)
    degree = models.CharField(max_length=20, choices=DEGREE_CHOICES)

    # Work address (optional)
    work_phone = models.CharField(max_length=30, blank=True)
    work_email = models.EmailField(blank=True)
    work_city = models.CharField(max_length=80, blank=True)
    work_zip_code = models.CharField('work ZIP code', max_length=20, blank=True)
    work_state = models.CharField('work division / state', max_length=80, blank=True)
    work_country = models.CharField(max_length=80, blank=True)

    student_id_card = models.FileField(
        'student ID card', upload_to=student_card_path, blank=True)
    payment_trx_id = models.CharField(
        'payment transaction ID', max_length=80, blank=True,
        help_text='Bank transaction ID given by the applicant.')
    payment_proof = models.FileField(
        'proof of payment', upload_to='applications/payments/', blank=True)

    # Review
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    admin_note = models.TextField(blank=True, help_text='Private note, never shown to the applicant.')
    signup_code = models.CharField(
        max_length=20, blank=True, editable=False,
        help_text='Made when you approve. The applicant needs it to create an account.')
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name='membership_application',
        help_text='Filled in when the applicant creates their account.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'membership application'

    def __str__(self):
        return f'{self.full_name} ({self.get_membership_type_display()})'

    @property
    def fee_text(self):
        return self.FEES.get(self.membership_type, '')

    @property
    def code_used(self):
        return self.user_id is not None

    def code_matches(self, value):
        return bool(self.signup_code) and normalize_code(value) == normalize_code(self.signup_code)

    def approve(self):
        """Mark approved and make the sign-up code (kept if one already exists)."""
        if not self.signup_code:
            self.signup_code = make_signup_code()
        self.status = self.APPROVED
        self.approved_at = timezone.now()
        self.save(update_fields=['status', 'signup_code', 'approved_at'])
        return self.signup_code


# ------------------------------------------------------- contact and newsletter
class ContactMessage(models.Model):
    """A message sent through the Contact form. Read it in the admin."""
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=200)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_handled = models.BooleanField(
        'handled', default=False, help_text='Tick once you have replied.')

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'contact message'

    def __str__(self):
        return f'{self.subject} ({self.name})'


class Subscriber(models.Model):
    """An email address signed up through the newsletter box in the footer."""
    email = models.EmailField(unique=True)
    subscribed_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(
        default=True, help_text='Untick to stop sending to this address.')

    class Meta:
        ordering = ['-subscribed_at']

    def __str__(self):
        return self.email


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


# ------------------------------------------------------------ activities, gallery
class Activity(models.Model):
    CATEGORY_CHOICES = [
        ('research-collaboration', 'Research Collaboration'),
        ('scientific-dissemination', 'Scientific Dissemination'),
        ('public-awareness', 'Public Awareness'),
        ('achievements', 'Achievements'),
    ]
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    summary = models.CharField(max_length=300, blank=True)
    body = models.TextField()
    image = models.ImageField(upload_to='activities/', blank=True)
    published_at = models.DateTimeField(default=timezone.now)
    is_published = models.BooleanField(default=True)

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ['-published_at']
        verbose_name_plural = 'activities'

    def __str__(self):
        return self.title


class GalleryPhoto(models.Model):
    image = models.ImageField(upload_to='gallery/')
    caption = models.CharField(max_length=200, blank=True)
    taken_on = models.DateField(default=timezone.localdate)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ['-taken_on', '-id']

    def __str__(self):
        return self.caption or f'Photo {self.pk}'


class PasswordResetCode(models.Model):
    """One live emailed code per account. Only its hash is stored."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(default=timezone.now)
    attempts = models.PositiveSmallIntegerField(default=0)


class Project(models.Model):
    """One card on the Activities page, with its own "View Project" page."""
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True)
    summary = models.TextField('short text', help_text='Shown on the Activities page.')
    body = models.TextField(
        'full details', blank=True, help_text='Shown on the View Project page.')
    image = models.ImageField(upload_to='projects/', blank=True)
    default_image = models.CharField(max_length=100, blank=True, editable=False)
    order = models.PositiveSmallIntegerField(default=0, help_text='Lower numbers first.')
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'Activities page project'

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('core:project_detail', args=[self.slug])

    @property
    def image_url(self):
        if self.image:
            return self.image.url
        return static(self.default_image or 'img/blog/1.jpg')
