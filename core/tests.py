from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import ContactMessage, Event, SitePublication, Subscriber


class ContactTests(TestCase):
    def test_contact_page_shows_only_the_dhaka_location(self):
        html = self.client.get(reverse('core:contact')).content.decode()
        self.assertIn('Department of Genetic Engineering and Biotechnology', html)
        self.assertIn('Dhaka-1000, Bangladesh', html)
        self.assertNotIn('New York', html)

    def test_valid_message_is_saved_and_redirects(self):
        r = self.client.post(reverse('core:contact'), {
            'name': 'Rahim', 'email': 'r@example.com',
            'subject': 'Hello', 'message': 'Membership question'})
        self.assertRedirects(r, reverse('core:thank_you'))
        self.assertEqual(ContactMessage.objects.get().subject, 'Hello')

    def test_invalid_message_is_not_saved(self):
        r = self.client.post(reverse('core:contact'), {
            'name': 'Rahim', 'email': 'not-an-email', 'subject': 'x', 'message': 'y'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_spam_trap_is_dropped_silently(self):
        r = self.client.post(reverse('core:contact'), {
            'name': 'Bot', 'email': 'b@example.com', 'subject': 's',
            'message': 'buy now', 'website': 'http://spam.example'})
        self.assertRedirects(r, reverse('core:thank_you'))
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_thank_you_page_loads(self):
        self.assertContains(self.client.get(reverse('core:thank_you')), 'Your message has been sent')


class NewsletterTests(TestCase):
    def post(self, **data):
        return self.client.post(reverse('core:subscribe'), data)

    def test_subscribe_saves_email_and_returns_to_page(self):
        r = self.post(email='Reader@Example.com', next='/about/')
        self.assertRedirects(r, '/about/#newsletter', fetch_redirect_response=False)
        self.assertEqual(Subscriber.objects.get().email, 'reader@example.com')

    def test_duplicate_address_is_stored_once(self):
        self.post(email='a@example.com', next='/')
        self.post(email='A@example.com', next='/')
        self.assertEqual(Subscriber.objects.count(), 1)

    def test_invalid_email_is_rejected(self):
        self.post(email='nope', next='/')
        self.assertEqual(Subscriber.objects.count(), 0)

    def test_spam_trap_is_dropped(self):
        self.post(email='a@example.com', next='/', website='x')
        self.assertEqual(Subscriber.objects.count(), 0)

    def test_redirect_cannot_leave_the_site(self):
        r = self.post(email='a@example.com', next='https://evil.example/')
        self.assertRedirects(r, '/#newsletter', fetch_redirect_response=False)

    def test_confirmation_message_shows_in_footer(self):
        r = self.client.post(reverse('core:subscribe'),
                             {'email': 'a@example.com', 'next': '/about/'}, follow=True)
        self.assertContains(r, 'Thank you for subscribing!')

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse('core:subscribe')).status_code, 405)


class PublicationTests(TestCase):
    def make(self, slug, category='notice', **kw):
        return SitePublication.objects.create(
            title=slug.title(), slug=slug, category=category, **kw)

    def test_only_published_items_are_listed(self):
        self.make('visible')
        self.make('draft', is_published=False)
        self.make('later', published_at=timezone.now() + timedelta(days=3))
        r = self.client.get(reverse('core:publications'))
        self.assertContains(r, 'Visible')
        self.assertNotContains(r, 'Draft')
        self.assertNotContains(r, 'Later')

    def test_category_pages_filter(self):
        self.make('a-notice', 'notice')
        self.make('a-report', 'annual-report')
        r = self.client.get(reverse('core:publication_category', args=['annual-report']))
        self.assertContains(r, 'A-Report')
        self.assertNotContains(r, 'A-Notice')
        self.assertContains(r, 'Annual Reports')

    def test_unknown_category_is_404(self):
        self.assertEqual(
            self.client.get(reverse('core:publication_category', args=['nope'])).status_code, 404)

    def test_detail_and_unpublished_detail(self):
        item = self.make('open', summary='Short text', body='Full text')
        self.make('hidden', is_published=False)
        self.assertContains(self.client.get(item.get_absolute_url()), 'Full text')
        self.assertEqual(
            self.client.get(reverse('core:publication_detail', args=['hidden'])).status_code, 404)

    def test_search(self):
        self.make('alpha', summary='genomics workshop')
        self.make('beta', summary='annual dinner')
        r = self.client.get(reverse('core:publications'), {'q': 'genomics'})
        self.assertContains(r, 'Alpha')
        self.assertNotContains(r, 'Beta')

    def test_menu_links_point_to_the_new_pages(self):
        html = self.client.get('/').content.decode()
        for slug in ('notice', 'annual-report', 'newsletter', 'special-publication'):
            self.assertIn(f'/publications/{slug}/', html)


class EventTests(TestCase):
    def make(self, slug, days, **kw):
        start = timezone.now() + timedelta(days=days)
        kw.setdefault('category', 'seminar')
        return Event.objects.create(title=slug.title(), slug=slug, starts_at=start, **kw)

    def listing(self, url='/events/', **params):
        return self.client.get(url, params)

    def test_upcoming_is_the_default_and_past_is_a_tab(self):
        self.make('coming', 10)
        self.make('gone', -10)
        r = self.listing()
        self.assertEqual([e.slug for e in r.context['page_obj']], ['coming'])
        r = self.listing(when='past')
        self.assertEqual([e.slug for e in r.context['page_obj']], ['gone'])
        self.assertEqual((r.context['upcoming_count'], r.context['past_count']), (1, 1))

    def test_upcoming_soonest_first_and_past_latest_first(self):
        self.make('later', 20)
        self.make('sooner', 5)
        self.make('old', -30)
        self.make('older', -90)
        self.assertEqual([e.slug for e in self.listing().context['page_obj']], ['sooner', 'later'])
        self.assertEqual([e.slug for e in self.listing(when='past').context['page_obj']],
                         ['old', 'older'])

    def test_unpublished_event_is_hidden(self):
        self.make('secret', 5, is_published=False)
        self.assertNotContains(self.listing(), 'Secret')
        self.assertEqual(self.client.get('/events/secret/').status_code, 404)

    def test_event_in_progress_counts_as_upcoming(self):
        e = self.make('ongoing', -1)
        e.ends_at = timezone.now() + timedelta(days=1)
        e.save()
        self.assertIn(e, Event.objects.upcoming())

    def test_event_without_end_time_stays_upcoming_until_the_end_of_its_day(self):
        earlier_today = timezone.localtime().replace(hour=0, minute=5)
        e = Event.objects.create(title='Webinar', slug='webinar', starts_at=earlier_today)
        self.assertTrue(e.is_upcoming)
        self.assertIn(e, Event.objects.upcoming())
        yesterday = Event.objects.create(title='Old', slug='old', starts_at=earlier_today - timedelta(days=1))
        self.assertFalse(yesterday.is_upcoming)
        self.assertIn(yesterday, Event.objects.past())

    def test_empty_state(self):
        self.assertContains(self.listing(), 'No upcoming events')

    # ---- categories
    def test_menu_has_the_four_categories(self):
        html = self.client.get('/').content.decode()
        for slug, label in (('seminar', 'Seminar'), ('workshop', 'Workshop'),
                            ('user-group-meeting', 'User Group Meeting'), ('conference', 'Conference')):
            self.assertIn(f'/events/{slug}/', html)
            self.assertIn(f'>{label}</a>', html)

    def test_category_pages_filter_and_have_their_own_heading(self):
        self.make('talk', 3, category='seminar')
        self.make('lab', 4, category='workshop')
        r = self.listing('/events/workshop/')
        self.assertEqual([e.slug for e in r.context['page_obj']], ['lab'])
        self.assertContains(r, 'Workshops')
        self.assertEqual(self.listing('/events/user-group-meeting/').status_code, 200)
        self.assertEqual(self.listing('/events/conference/').status_code, 200)

    def test_category_urls_do_not_swallow_event_urls(self):
        e = self.make('agm-2027', 5)
        self.assertEqual(self.client.get('/events/agm-2027/').status_code, 200)
        self.assertEqual(e.get_absolute_url(), '/events/agm-2027/')

    def test_an_event_cannot_use_a_category_name_as_its_address(self):
        from django.core.exceptions import ValidationError
        e = Event(title='X', slug='seminar', starts_at=timezone.now())
        with self.assertRaises(ValidationError):
            e.full_clean()

    def test_end_must_be_after_start(self):
        from django.core.exceptions import ValidationError
        now = timezone.now()
        e = Event(title='X', slug='x', starts_at=now, ends_at=now - timedelta(hours=1))
        with self.assertRaises(ValidationError):
            e.full_clean()

    # ---- pagination and search
    def test_list_is_paginated_with_nine_per_page(self):
        for i in range(12):
            self.make(f'e{i:02d}', i + 1)
        r = self.listing()
        self.assertEqual(len(r.context['page_obj']), 9)
        self.assertContains(r, 'Next &raquo;')
        r2 = self.listing(page=2)
        self.assertEqual(len(r2.context['page_obj']), 3)
        self.assertEqual(self.listing(page=99).context['page_obj'].number, 2)   # clamps, no 404

    def test_pagination_keeps_the_filter_in_its_links(self):
        for i in range(10):
            self.make(f'w{i}', i + 1, category='workshop')
        r = self.listing('/events/workshop/', when='upcoming')
        self.assertContains(r, 'page=2&amp;when=upcoming')

    def test_search(self):
        self.make('alpha', 3, summary='genomics bootcamp')
        self.make('beta', 4, summary='annual dinner')
        r = self.listing(q='genomics')
        self.assertContains(r, 'Alpha')
        self.assertNotContains(r, 'Beta')

    # ---- detail page and online meetings
    def test_detail_shows_venue_and_register_button_only_when_upcoming(self):
        e = self.make('conf', 5, venue='TSC, DU', registration_link='https://example.com/reg')
        r = self.client.get(e.get_absolute_url())
        self.assertContains(r, 'TSC, DU')
        self.assertContains(r, 'https://example.com/reg')
        old = self.make('old-conf', -5, registration_link='https://example.com/old')
        self.assertNotContains(self.client.get(old.get_absolute_url()), 'https://example.com/old')
        self.assertContains(self.client.get(old.get_absolute_url()), 'Finished')

    def test_zoom_link_shows_a_join_button_with_details(self):
        e = self.make('webinar', 2, mode='online', meeting_link='https://zoom.us/j/123',
                      meeting_details='Meeting ID 123, passcode 2468')
        r = self.client.get(e.get_absolute_url())
        self.assertContains(r, 'href="https://zoom.us/j/123"')
        self.assertContains(r, 'Join online')
        self.assertContains(r, 'passcode 2468')
        self.assertContains(r, 'rel="noopener noreferrer"')

    def test_link_disappears_once_the_event_is_over(self):
        e = self.make('done', -3, mode='online', meeting_link='https://zoom.us/j/999')
        self.assertNotContains(self.client.get(e.get_absolute_url()), 'zoom.us/j/999')

    def test_members_only_link_is_hidden_from_visitors_and_shown_after_sign_in(self):
        e = self.make('closed', 2, mode='online', meeting_link='https://zoom.us/j/555',
                      meeting_details='passcode 1111', link_members_only=True)
        r = self.client.get(e.get_absolute_url())
        self.assertNotContains(r, 'zoom.us/j/555')
        self.assertNotContains(r, 'passcode 1111')
        self.assertContains(r, 'Sign in')
        self.assertContains(r, '/signin/?next=/events/closed/')
        self.client.force_login(User.objects.create_user('mem', 'm@example.com', 'x-pass-12345'))
        r = self.client.get(e.get_absolute_url())
        self.assertContains(r, 'zoom.us/j/555')
        self.assertContains(r, 'passcode 1111')

    def test_meeting_link_never_appears_in_the_list(self):
        self.make('hidden-link', 2, mode='online', meeting_link='https://zoom.us/j/777')
        self.assertNotContains(self.listing(), 'zoom.us/j/777')

    def test_online_badge_shows_on_cards(self):
        self.make('web', 2, mode='online')
        self.make('mixed', 3, mode='hybrid')
        html = self.listing().content.decode()
        self.assertIn('ev-chip online', html)
        self.assertIn('In person + online', html)

    def test_admin_event_form_has_the_new_fields(self):
        admin = User.objects.create_superuser('boss', 'b@example.com', 'pw-12345-xyz')
        self.client.force_login(admin)
        html = self.client.get(reverse('admin:core_event_add')).content.decode()
        for name in ('category', 'mode', 'meeting_link', 'meeting_details', 'link_members_only'):
            self.assertIn(f'name="{name}"', html)


class SiteWideTests(TestCase):
    PAGES = ['/', '/about/', '/constitution/', '/news/', '/events/', '/publications/',
             '/contact/', '/policy-and-advocacy/', '/service/', '/activities/']

    def test_sponsor_logo_strip_is_gone_everywhere(self):
        for url in self.PAGES:
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200)
                self.assertNotContains(r, 'img/partner/')

    def test_convener_note_is_hidden_on_home(self):
        self.assertNotContains(self.client.get('/'), 'A Note from')

    def test_footer_has_working_newsletter_form(self):
        html = self.client.get('/about/').content.decode()
        self.assertIn(f'action="{reverse("core:subscribe")}"', html)
        self.assertIn('name="email"', html)

    def test_home_contact_form_posts_to_contact_view(self):
        html = self.client.get('/').content.decode()
        self.assertIn(f'action="{reverse("core:contact")}"', html)


# ====================================================================== membership
from django.contrib.auth import get_user_model
from django.core import mail as django_mail
from django.core.files.uploadedfile import SimpleUploadedFile

from .models import MemberCategory, MembershipApplication, Profile

User = get_user_model()

APPLICATION = {
    'membership_type': 'general', 'full_name': 'Rahim Uddin', 'phone': '01700000000',
    'email': 'rahim@example.com', 'address_line1': '12 Road', 'city': 'Dhaka',
    'country': 'Bangladesh', 'organization': 'University of Dhaka', 'department': 'Genetics', 'education_department': 'Genetics',
    'designation': 'Lecturer', 'institution': 'University of Dhaka', 'degree': 'Masters',
}


def solve_captcha(client):
    """Load the captcha picture, then read the letters it shows from the session."""
    client.get(reverse('core:apply_captcha'))
    return client.session['apply_captcha']


class ApplyTests(TestCase):
    def submit(self, **extra):
        self.client.get(reverse('core:apply'))
        data = dict(APPLICATION, captcha_answer=solve_captcha(self.client), **extra)
        return self.client.post(reverse('core:apply'), data)

    def test_form_page_loads_with_types_and_question(self):
        r = self.client.get(reverse('core:apply'))
        self.assertContains(r, 'Choose Membership Type')
        self.assertContains(r, 'Life Member')
        self.assertContains(r, 'General Member (Student)')
        self.assertContains(r, reverse('core:apply_captcha'))

    def test_valid_application_is_saved_as_pending(self):
        r = self.submit()
        self.assertRedirects(r, reverse('core:apply_done'))
        app = MembershipApplication.objects.get()
        self.assertEqual(app.status, 'pending')
        self.assertEqual(app.email, 'rahim@example.com')
        self.assertEqual(app.signup_code, '')

    def test_wrong_captcha_is_rejected(self):
        self.client.get(reverse('core:apply'))
        solve_captcha(self.client)
        data = dict(APPLICATION, captcha_answer='WRONG')
        r = self.client.post(reverse('core:apply'), data)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 0)

    def test_captcha_picture_is_a_fresh_png_each_time(self):
        r1 = self.client.get(reverse('core:apply_captcha'))
        code1 = self.client.session['apply_captcha']
        r2 = self.client.get(reverse('core:apply_captcha'))
        self.assertEqual(r1['Content-Type'], 'image/png')
        self.assertTrue(r1.content.startswith(b'\x89PNG'))
        self.assertIn('no-store', r1['Cache-Control'])
        self.assertEqual(len(code1), 5)
        self.assertNotEqual(r1.content, r2.content)

    def test_captcha_accepts_small_letters_and_spaces(self):
        self.client.get(reverse('core:apply'))
        code = solve_captcha(self.client)
        data = dict(APPLICATION, captcha_answer=' ' + code.lower() + ' ')
        r = self.client.post(reverse('core:apply'), data)
        self.assertRedirects(r, reverse('core:apply_done'))

    def test_old_picture_stops_working_once_a_new_one_is_shown(self):
        old = solve_captcha(self.client)
        solve_captcha(self.client)                              # "New picture" clicked
        r = self.client.post(reverse('core:apply'), dict(APPLICATION, captcha_answer=old))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 0)

    def test_captcha_cannot_be_replayed_after_a_good_submit(self):
        self.client.get(reverse('core:apply'))
        code = solve_captcha(self.client)
        self.client.post(reverse('core:apply'), dict(APPLICATION, captcha_answer=code))
        again = dict(APPLICATION, email='second@example.com', captcha_answer=code)
        r = self.client.post(reverse('core:apply'), again)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 1)

    def test_posting_without_ever_loading_the_picture_fails(self):
        r = self.client.post(reverse('core:apply'), dict(APPLICATION, captcha_answer='ABCDE'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 0)

    def test_form_has_no_profile_photo(self):
        html = self.client.get(reverse('core:apply')).content.decode()
        self.assertNotIn('profile_image', html)
        self.assertNotIn('Profile image', html)
        self.assertNotIn('Profile Photo', html)
        self.assertIn('Proof of payment', html)

    def test_spam_trap_is_dropped(self):
        r = self.submit(website='http://spam.example')
        self.assertRedirects(r, reverse('core:apply_done'))
        self.assertEqual(MembershipApplication.objects.count(), 0)

    def test_same_email_cannot_apply_twice(self):
        self.submit()
        r = self.submit()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 1)

    def test_existing_account_email_is_refused(self):
        User.objects.create_user('someone', 'rahim@example.com', 'x-pass-12345')
        r = self.submit()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 0)

    def test_payment_proof_must_be_an_image_or_pdf(self):
        self.client.get(reverse('core:apply'))
        bad = SimpleUploadedFile('virus.exe', b'x')
        data = dict(APPLICATION, captcha_answer=solve_captcha(self.client), payment_proof=bad)
        r = self.client.post(reverse('core:apply'), data)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 0)

    def test_menu_has_categories_and_apply_link(self):
        html = self.client.get('/').content.decode()
        for slug in ('founding-member', 'advisory-committee', 'executive-committee',
                     'life-member', 'general-member', 'general-member-student'):
            self.assertIn(f'/members/{slug}/', html)
        self.assertIn(reverse('core:apply'), html)


class SignupGateTests(TestCase):
    def setUp(self):
        self.app = MembershipApplication.objects.create(
            **{k: v for k, v in APPLICATION.items() if k != 'degree'}, degree='Masters')
        self.url = reverse('core:signup')

    def data(self, code, email='rahim@example.com'):
        return {'approval_code': code, 'email': email, 'username': 'rahim',
                'password1': 'Str0ng-pass-9921', 'password2': 'Str0ng-pass-9921'}

    def test_pending_application_cannot_sign_up(self):
        r = self.client.post(self.url, self.data('BSB-AAAA-BBBB'))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username='rahim').exists())

    def test_stranger_without_application_cannot_sign_up(self):
        r = self.client.post(self.url, self.data('BSB-AAAA-BBBB', 'nobody@example.com'))
        self.assertFalse(User.objects.filter(username='rahim').exists())
        self.assertContains(r, 'does not match')

    def test_wrong_code_is_refused(self):
        self.app.approve()
        r = self.client.post(self.url, self.data('BSB-WRONG-CODE'))
        self.assertFalse(User.objects.filter(username='rahim').exists())
        self.assertEqual(r.status_code, 200)

    def test_right_code_creates_account_profile_and_uses_up_the_code(self):
        code = self.app.approve()
        r = self.client.post(self.url, self.data(code.lower().replace('-', ' ')))
        self.assertRedirects(r, reverse('core:my_profile'), fetch_redirect_response=False)
        user = User.objects.get(username='rahim')
        profile = user.profile
        self.assertEqual(profile.full_name, 'Rahim Uddin')
        self.assertEqual(profile.category.slug, 'general-member')
        self.assertEqual(profile.status, Profile.APPROVED)
        self.assertEqual(profile.education_set.get().degree, 'Masters (M.Sc.)')
        self.app.refresh_from_db()
        self.assertEqual(self.app.user, user)
        # the same code cannot be used again
        self.client.logout()
        again = self.data(code)
        again.update(username='other', email='rahim@example.com')
        self.client.post(self.url, again)
        self.assertFalse(User.objects.filter(username='other').exists())

    def test_student_and_life_go_to_their_own_categories(self):
        self.app.membership_type = 'student'
        self.app.save()
        code = self.app.approve()
        self.client.post(self.url, self.data(code))
        self.assertEqual(User.objects.get(username='rahim').profile.category.slug,
                         'general-member-student')

    def test_signup_page_asks_for_the_code(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'Sign-up code')
        self.assertContains(r, reverse('core:apply'))


class ApprovalAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss', 'boss@example.com', 'pw-12345-xyz')
        self.client.force_login(self.admin)
        self.app = MembershipApplication.objects.create(
            **{k: v for k, v in APPLICATION.items() if k != 'degree'}, degree='Masters')

    def run_action(self, action):
        return self.client.post(
            reverse('admin:core_membershipapplication_changelist'),
            {'action': action, '_selected_action': [self.app.pk]}, follow=True)

    def test_approve_action_sets_status_makes_code_and_emails_it(self):
        r = self.run_action('approve_applications')
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, 'approved')
        self.assertRegex(self.app.signup_code, r'^BSB-[A-Z0-9]{4}-[A-Z0-9]{4}$')
        self.assertContains(r, self.app.signup_code)          # admin sees it too
        self.assertEqual(len(django_mail.outbox), 1)
        self.assertEqual(django_mail.outbox[0].to, ['rahim@example.com'])
        self.assertIn(self.app.signup_code, django_mail.outbox[0].body)

    def test_message_is_honest_when_email_is_not_set_up(self):
        from django.test import override_settings
        console = {'default': {'BACKEND': 'django.core.mail.backends.console.EmailBackend'}}
        with override_settings(MAILERS=console):
            r = self.run_action('approve_applications')
        self.app.refresh_from_db()
        self.assertContains(r, 'NO EMAIL WAS SENT')
        self.assertContains(r, self.app.signup_code)

    def test_message_reports_a_mail_server_failure(self):
        from django.test import override_settings
        broken = {'default': {'BACKEND': 'core.tests.BrokenMailBackend'}}
        with override_settings(MAILERS=broken):
            r = self.run_action('approve_applications')
        self.app.refresh_from_db()
        self.assertContains(r, 'could not be sent')
        self.assertContains(r, self.app.signup_code)
        self.assertEqual(self.app.status, 'approved')          # still approved

    def test_reject_action(self):
        self.run_action('reject_applications')
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, 'rejected')

    def test_application_admin_pages_open(self):
        self.assertEqual(self.client.get(
            reverse('admin:core_membershipapplication_changelist')).status_code, 200)
        self.assertEqual(self.client.get(
            reverse('admin:core_membershipapplication_change', args=[self.app.pk])).status_code, 200)


class MemberListTests(TestCase):
    def member(self, username, name, slug, **kw):
        user = User.objects.create_user(username, f'{username}@example.com', 'x-pass-12345')
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.full_name = name
        profile.category = MemberCategory.objects.get(slug=slug)
        profile.status = kw.pop('status', Profile.APPROVED)
        for k, v in kw.items():
            setattr(profile, k, v)
        profile.save()
        return profile

    def test_committee_page_uses_the_committee_role_as_designation_without_photos(self):
        p = self.member('rahim', 'Dr Rahim', 'advisory-committee',
                        committee_role='Chief Adviser', designation='Professor',
                        photo='members/secret.jpg')
        html = self.client.get(reverse('core:members', args=['advisory-committee'])).content.decode()
        self.assertIn('<th class="ml-des">Designation</th>', html)
        self.assertIn('Chief Adviser', html)
        self.assertNotIn('>Professor<', html)                 # the committee role wins here
        self.assertIn(f'href="{p.get_absolute_url()}"', html)
        self.assertNotIn('secret.jpg', html)
        self.assertNotIn('<img src="/static/img/team/1.png"', html)

    def test_member_pages_are_tables_with_all_columns_and_a_profile_button(self):
        p = self.member('karim', 'Karim Ali', 'life-member', designation='Professor',
                        department='Biochemistry', institution='University of Dhaka',
                        research_interests='Genomics, Proteomics', photo='members/secret.jpg')
        html = self.client.get(reverse('core:members', args=['life-member'])).content.decode()
        for heading in ('Name', 'Designation', 'Department', 'Institution',
                        'Research Interest', 'Profile'):
            self.assertIn(f'>{heading}</th>', html.replace('<th class="ml-des">', '<th>'))
        for value in ('Karim Ali', 'Professor', 'Biochemistry', 'University of Dhaka',
                      'Genomics, Proteomics'):
            self.assertIn(value, html)
        self.assertIn(f'<a class="ml-btn" href="{p.get_absolute_url()}">Visit Profile</a>', html)
        self.assertNotIn('secret.jpg', html)                  # no photos in the lists

    def test_student_and_general_pages_have_the_same_table(self):
        for slug in ('general-member', 'general-member-student'):
            html = self.client.get(reverse('core:members', args=[slug])).content.decode()
            self.assertIn('class="ml-search"', html)
            self.assertIn('Search', html)

    def test_cells_stay_on_one_line(self):
        html = self.client.get(reverse('core:members', args=['life-member'])).content.decode()
        self.assertIn('white-space:nowrap', html)
        self.assertIn('text-overflow:ellipsis', html)

    def test_long_text_is_cut_with_the_full_text_in_a_tooltip(self):
        long = 'Genomics, Proteomics, Metabolomics, Transcriptomics, Epigenomics'
        self.member('a', 'Aaa', 'life-member', research_interests=long)
        html = self.client.get(reverse('core:members', args=['life-member'])).content.decode()
        self.assertIn(f'title="{long}"', html)

    def test_pending_members_are_hidden_and_order_is_respected(self):
        self.member('a', 'Aaa', 'advisory-committee', display_order=2, committee_role='Treasurer')
        self.member('b', 'Bbb', 'advisory-committee', display_order=1, committee_role='President')
        self.member('c', 'Ccc', 'advisory-committee', status=Profile.PENDING)
        r = self.client.get(reverse('core:members', args=['advisory-committee']))
        self.assertEqual([m.full_name for m in r.context['members']], ['Bbb', 'Aaa'])

    def test_unknown_category_is_404(self):
        self.assertEqual(self.client.get('/members/nope/').status_code, 404)

    def test_default_categories_exist_in_the_right_order(self):
        names = list(MemberCategory.objects.values_list('name', flat=True))
        self.assertEqual(names, ['Founding Members', 'Advisory Committee', 'Executive Committee',
                                 'Life Members', 'General Members', 'General Members (Student)', 'Institutional Representatives', 'Wings'])
        self.assertTrue(MemberCategory.objects.get(slug='executive-committee').show_designation)
        self.assertEqual(MemberCategory.objects.get(slug='founding-member').static_group, 'founding')
        self.assertEqual(MemberCategory.objects.get(slug='executive-committee').static_group, 'executive')
        self.assertEqual(MemberCategory.objects.get(slug='advisory-committee').static_group, '')


class HomeAndAboutTests(TestCase):
    def test_home_has_welcome_title_and_no_slider_images(self):
        import re
        html = re.sub(r'<!--.*?-->', '', self.client.get('/').content.decode(), flags=re.S)
        self.assertIn('Welcome to', html)
        self.assertIn('Bangladesh Society for Bioinformatics', html)
        self.assertNotIn('img/bg/1.jpg', html)
        self.assertNotIn('kenburns', html)
        self.assertNotIn('img/icon/', html)
        self.assertNotIn("[Member's quote", html)
        self.assertNotIn('long established fact', html)

    def test_first_screen_uses_the_hero_picture_with_title_and_two_buttons(self):
        html = self.client.get('/').content.decode()
        self.assertIn('img/bg/home-hero.jpg', html)
        self.assertIn('class="hm-hero"', html)
        self.assertIn('<small>Welcome to</small><span>Bangladesh Society for Bioinformatics</span>', html)
        import re
        self.assertEqual(len(re.findall(r'class="hm-btn(?: ghost)?"', html)), 3)   # Apply, About, Join band
        self.assertNotIn('hm-helix', html)

    def test_what_we_do_has_six_linked_cards(self):
        html = self.client.get('/').content.decode()
        self.assertEqual(html.count('class="hm-card"'), 6)
        for title in ('Research Collaboration', 'Training &amp; Workshops', 'Policy &amp; Advocacy'):
            self.assertIn(title, html)

    def test_about_has_five_founding_committee_cards(self):
        html = self.client.get('/about/').content.decode()
        self.assertEqual(html.count('class="fc-card"'), 5)
        self.assertNotIn('img/team/1.png', html)



# ================================================================ typed-in committee pages
from .models import CommitteeMember


class CommitteePageTests(TestCase):
    founding_url = '/members/founding-member/'
    executive_url = '/members/executive-committee/'

    def test_founding_page_has_five_cards_with_placeholder_photo(self):
        html = self.client.get(self.founding_url).content.decode()
        self.assertEqual(html.count('class="fc-card"'), 5)
        self.assertEqual(html.count('img/team/placeholder.svg'), 5)
        for role in ('Convener', 'Joint Convener', 'General Secretary'):
            self.assertIn(role, html)

    def test_executive_designation_column_is_wide_and_single_line(self):
        html = self.client.get('/members/executive-committee/').content.decode()
        self.assertIn('<th class="ml-des">Designation</th>', html)
        self.assertIn('<td class="ml-des">General Secretary</td>', html)
        self.assertRegex(html, r'\.ml-table \.ml-des \{ min-width:\d+px; \}')
        self.assertIn('white-space:nowrap', html)

    def test_executive_page_is_a_name_and_designation_table(self):
        r = self.client.get(self.executive_url)
        self.assertContains(r, '<th class="ml-des">Designation</th>')
        self.assertEqual([e.designation for e in r.context['entries']],
                         ['President', 'Vice-President', 'General Secretary',
                          'Joint Secretary', 'Treasurer'])
        self.assertNotContains(r, 'placeholder.svg')          # no photos in the table

    def test_member_pages_have_no_become_a_member_banner(self):
        for slug in ('founding-member', 'executive-committee', 'advisory-committee',
                     'life-member', 'general-member', 'general-member-student'):
            with self.subTest(slug=slug):
                r = self.client.get(f'/members/{slug}/')
                self.assertEqual(r.status_code, 200)
                self.assertNotContains(r, 'Want to become a member')

    def test_hidden_entries_are_not_shown(self):
        e = CommitteeMember.objects.filter(group='executive').first()
        e.name = 'Secret Person'
        e.is_active = False
        e.save()
        self.assertNotContains(self.client.get(self.executive_url), 'Secret Person')

    def test_name_links_to_profile_only_for_public_profiles(self):
        user = User.objects.create_user('dr.x', 'x@example.com', 'x-pass-12345')
        profile, _ = Profile.objects.get_or_create(user=user)
        entry = CommitteeMember.objects.filter(group='executive').first()
        entry.name, entry.user = 'Dr X', user
        entry.save()
        # pending profile: public link would 404, so plain text
        self.assertNotContains(self.client.get(self.executive_url), profile.get_absolute_url())
        profile.status = Profile.APPROVED
        profile.save()
        self.assertContains(self.client.get(self.executive_url),
                            f'<a href="{profile.get_absolute_url()}">Dr X</a>', html=False)

    def test_own_photo_replaces_the_placeholder(self):
        e = CommitteeMember.objects.filter(group='founding').first()
        e.photo = 'committee/real.jpg'
        e.save()
        html = self.client.get(self.founding_url).content.decode()
        self.assertIn('committee/real.jpg', html)
        self.assertEqual(html.count('img/team/placeholder.svg'), 4)

    def test_about_page_shows_the_same_founding_entries(self):
        e = CommitteeMember.objects.filter(group='founding').first()
        e.name = 'Prof. Founder One'
        e.save()
        html = self.client.get('/about/').content.decode()
        self.assertIn('Prof. Founder One', html)
        self.assertEqual(html.count('class="fc-card"'), 5)

    def test_empty_group_says_to_be_announced(self):
        CommitteeMember.objects.filter(group='executive').delete()
        self.assertContains(self.client.get(self.executive_url), 'To be announced')


class CommitteeAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss', 'boss@example.com', 'pw-12345-xyz')
        self.client.force_login(self.admin)

    def test_admin_sections_open_and_include_the_drag_script(self):
        for name in ('foundingmember', 'executivemember'):
            r = self.client.get(reverse(f'admin:core_{name}_changelist'))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'admin_reorder.js')
            self.assertEqual(self.client.get(reverse(f'admin:core_{name}_add')).status_code, 200)

    def test_each_section_lists_only_its_own_people(self):
        r = self.client.get(reverse('admin:core_executivemember_changelist'))
        self.assertContains(r, 'Treasurer')
        self.assertNotContains(r, 'Convener')

    def test_adding_in_executive_section_sets_group_and_goes_last(self):
        r = self.client.post(reverse('admin:core_executivemember_add'), {
            'name': 'Dr New Person', 'designation': 'Member', 'order': 0, 'is_active': 'on'})
        self.assertEqual(r.status_code, 302)
        new = CommitteeMember.objects.get(name='Dr New Person')
        self.assertEqual(new.group, 'executive')
        self.assertEqual(new.order, 6)                          # after the 5 seeded rows
        entries = self.client.get('/members/executive-committee/').context['entries']
        self.assertEqual(list(entries)[-1].name, 'Dr New Person')

    def test_reordering_in_the_list_changes_the_page(self):
        rows = list(CommitteeMember.objects.filter(group='executive').order_by('order'))
        new_order = list(reversed(rows))            # Treasurer first ... President last
        data = {'form-TOTAL_FORMS': len(rows), 'form-INITIAL_FORMS': len(rows),
                'form-MIN_NUM_FORMS': 0, 'form-MAX_NUM_FORMS': 1000, '_save': 'Save'}
        for i, row in enumerate(new_order):
            data[f'form-{i}-id'] = row.pk
            data[f'form-{i}-order'] = i + 1
            data[f'form-{i}-is_active'] = 'on'
        r = self.client.post(reverse('admin:core_executivemember_changelist'), data)
        self.assertEqual(r.status_code, 302)
        page = self.client.get('/members/executive-committee/').context['entries']
        self.assertEqual([e.designation for e in page][0], 'Treasurer')
        self.assertEqual([e.designation for e in page][-1], 'President')

    def test_founding_section_has_a_photo_field_and_executive_does_not(self):
        self.assertContains(self.client.get(reverse('admin:core_foundingmember_add')), 'name="photo"')
        self.assertNotContains(self.client.get(reverse('admin:core_executivemember_add')), 'name="photo"')

    def test_account_can_be_chosen_by_username(self):
        user = User.objects.create_user('dr.y', 'y@example.com', 'x-pass-12345')
        r = self.client.post(reverse('admin:core_executivemember_add'), {
            'name': 'Dr Y', 'designation': 'Adviser', 'user': user.pk, 'order': 0, 'is_active': 'on'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(CommitteeMember.objects.get(name='Dr Y').user, user)



from django.core.mail.backends.base import BaseEmailBackend


class BrokenMailBackend(BaseEmailBackend):
    """Stands in for a mail server that refuses the login."""
    def send_messages(self, email_messages):
        raise OSError('Authentication failed')


# ============================================================ bulk import of names
import io

from django.core.files.uploadedfile import SimpleUploadedFile as Upload

from . import name_import


def make_xlsx(sheets):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


RECORD_ROWS = [
    ['Bangladesh Society of Bioinformatics'], ['The Life Members'], [],
    ['Member ID', 'Name and address', 'Contact number', 'E mail address', 'Date admitted'],
    ['LM1', 'Dr Syed Qadri', '01713000000', 'q@example.com', '2009-06-27'],
    [None, 'Professor, Dept of BMB, DU'],
    ['LM2', 'Dr Abdur Sikder', '01924000000'],
    [None, 'Visiting Scientist'], [None, 'Centre of Excellence, DU'],
    ['LM3', 'Dr Zeba Seraj'],
]


class NameReaderTests(TestCase):
    def test_pasted_lines_are_cleaned(self):
        self.assertEqual(
            name_import.names_from_text('1. Dr Rahim\n2) Karima Begum\n\nNameer Hasan\n  Sadia   Islam  \nkarima begum'),
            ['Dr Rahim', 'Karima Begum', 'Nameer Hasan', 'Sadia Islam'])

    def test_membership_record_layout_skips_address_lines(self):
        data = make_xlsx([('LM', RECORD_ROWS)])
        blocks = name_import.read_upload(Upload('record.xlsx', data))
        self.assertEqual(blocks, [('LM', ['Dr Syed Qadri', 'Dr Abdur Sikder', 'Dr Zeba Seraj'])])

    def test_every_sheet_is_read_and_empty_ones_dropped(self):
        data = make_xlsx([('A', RECORD_ROWS), ('Empty', [[], []]), ('B', [['Name'], ['Nasir Uddin']])])
        blocks = name_import.read_upload(Upload('m.xlsx', data))
        self.assertEqual([label for label, _ in blocks], ['A', 'B'])
        self.assertEqual(blocks[1][1], ['Nasir Uddin'])

    def test_csv_with_header_and_without(self):
        with_header = Upload('a.csv', b'Serial,Full Name,Phone\n1,Rahim Uddin,017\n2,Karima Begum,018\n')
        self.assertEqual(name_import.read_upload(with_header)[0][1], ['Rahim Uddin', 'Karima Begum'])
        plain = Upload('b.csv', b'Rahim Uddin\nKarima Begum\n')
        self.assertEqual(name_import.read_upload(plain)[0][1], ['Rahim Uddin', 'Karima Begum'])

    def test_bad_files_give_clear_errors(self):
        with self.assertRaises(name_import.NameImportError):
            name_import.read_upload(Upload('x.exe', b'abc'))
        with self.assertRaises(name_import.NameImportError):
            name_import.read_upload(Upload('x.csv', b'\n\n'))
        with self.assertRaises(name_import.NameImportError):
            name_import.read_upload(Upload('x.xlsx', b'not really excel'))

    def test_phone_numbers_and_emails_are_never_taken(self):
        data = make_xlsx([('LM', RECORD_ROWS)])
        names = name_import.read_upload(Upload('r.xlsx', data))[0][1]
        text = ' '.join(names)
        self.assertNotIn('0171', text)
        self.assertNotIn('@', text)


class ImportNamesAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss', 'boss@example.com', 'pw-12345-xyz')
        self.client.force_login(self.admin)
        self.url = reverse('admin:core_executivemember_import')

    def parse(self, **data):
        data.setdefault('step', 'parse')
        data.setdefault('designation', 'NA')
        return self.client.post(self.url, data)

    def test_button_and_form_are_there(self):
        r = self.client.get(reverse('admin:core_executivemember_changelist'))
        self.assertContains(r, 'Import names')
        self.assertContains(self.client.get(self.url), 'Show preview')

    def test_only_admins_can_open_it(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_paste_preview_then_add_everyone_with_designation_na(self):
        r = self.parse(pasted='Dr Rahim\nKarima Begum\nSadia Islam')
        self.assertContains(r, 'Add these names')
        self.assertContains(r, 'Dr Rahim')
        self.assertEqual(CommitteeMember.objects.filter(name='Dr Rahim').count(), 0)   # preview only
        r = self.client.post(self.url, {
            'step': 'confirm', 'count': 1, 'designation': 'NA', 'use_0': 'on',
            'names_0': 'Dr Rahim\nKarima Begum\nSadia Islam', 'remove_placeholders': 'on'})
        self.assertEqual(r.status_code, 302)
        people = CommitteeMember.objects.filter(group='executive')
        self.assertEqual([p.name for p in people.order_by('order')],
                         ['Dr Rahim', 'Karima Begum', 'Sadia Islam'])      # placeholders gone
        self.assertEqual({p.designation for p in people}, {'NA'})
        page = self.client.get('/members/executive-committee/')
        self.assertContains(page, 'Karima Begum')

    def test_new_names_go_to_the_end_and_duplicates_are_skipped(self):
        CommitteeMember.objects.filter(group='executive').delete()
        first = CommitteeMember.objects.create(group='executive', name='Dr Rahim', designation='President')
        self.client.post(self.url, {'step': 'confirm', 'count': 1, 'designation': 'NA', 'use_0': 'on',
                                    'names_0': 'dr rahim\nNew Person\nNew Person'})
        names = list(CommitteeMember.objects.filter(group='executive').order_by('order')
                     .values_list('name', 'designation'))
        self.assertEqual(names, [('Dr Rahim', 'President'), ('New Person', 'NA')])

    def test_unticked_list_is_not_added(self):
        self.client.post(self.url, {'step': 'confirm', 'count': 2, 'designation': 'NA',
                                    'use_1': 'on', 'names_0': 'Skip Me', 'names_1': 'Keep Me'})
        self.assertFalse(CommitteeMember.objects.filter(name='Skip Me').exists())
        self.assertTrue(CommitteeMember.objects.filter(name='Keep Me', group='executive').exists())

    def test_upload_spreadsheet_shows_one_list_per_sheet(self):
        data = make_xlsx([('LM', RECORD_ROWS), ('FM', [['Name'], ['Nasir Uddin']])])
        r = self.parse(file=Upload('record.xlsx', data))
        self.assertContains(r, 'LM &mdash; 3 names')
        self.assertContains(r, 'FM &mdash; 1 name')
        self.assertNotContains(r, 'Visiting Scientist')

    def test_empty_submission_shows_an_error(self):
        r = self.parse()
        self.assertContains(r, 'Choose a file or paste some names')

    def test_founding_section_can_import_too(self):
        url = reverse('admin:core_foundingmember_import')
        self.client.post(url, {'step': 'confirm', 'count': 1, 'designation': 'NA', 'use_0': 'on',
                               'names_0': 'Founder One'})
        self.assertEqual(CommitteeMember.objects.get(name='Founder One').group, 'founding')



# ================================================================ member search
class MemberSearchTests(TestCase):
    def setUp(self):
        self.cat = MemberCategory.objects.get(slug='life-member')
        rows = [
            ('rahim', 'Dr Abdur Rahim', 'Professor', 'Biochemistry', 'University of Dhaka', 'Genomics, Proteomics'),
            ('karima', 'Karima Begum', 'Lecturer', 'Microbiology', 'Jahangirnagar University', 'Metabarcoding'),
            ('nasir', 'Nasir Uddin', 'Research Fellow', 'Genetic Engineering', 'BCSIR', 'Machine learning, Genomics'),
        ]
        for username, name, des, dept, inst, res in rows:
            user = User.objects.create_user(username, f'{username}@example.com', 'x-pass-12345')
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.full_name, profile.designation, profile.department = name, des, dept
            profile.institution, profile.research_interests = inst, res
            profile.category, profile.status = self.cat, Profile.APPROVED
            profile.save()
        self.url = reverse('core:members', args=['life-member'])

    def names(self, **params):
        r = self.client.get(self.url, params)
        return sorted(m.full_name for m in r.context['members'])

    def test_search_by_name(self):
        self.assertEqual(self.names(q='karima'), ['Karima Begum'])

    def test_search_by_designation(self):
        self.assertEqual(self.names(q='lecturer'), ['Karima Begum'])

    def test_search_by_department(self):
        self.assertEqual(self.names(q='biochem'), ['Dr Abdur Rahim'])

    def test_search_by_institution(self):
        self.assertEqual(self.names(q='bcsir'), ['Nasir Uddin'])

    def test_search_by_research_interest(self):
        self.assertEqual(self.names(q='genomics'), ['Dr Abdur Rahim', 'Nasir Uddin'])

    def test_search_by_username(self):
        self.assertEqual(self.names(q='nasir'), ['Nasir Uddin'])

    def test_every_word_must_match(self):
        self.assertEqual(self.names(q='genomics dhaka'), ['Dr Abdur Rahim'])
        self.assertEqual(self.names(q='genomics lecturer'), [])

    def test_search_is_case_insensitive_and_ignores_extra_spaces(self):
        self.assertEqual(self.names(q='  GENETIC   engineering '), ['Nasir Uddin'])

    def test_no_match_shows_a_message_and_clear_link(self):
        r = self.client.get(self.url, {'q': 'zzzz'})
        self.assertContains(r, 'No members match your search.')
        self.assertContains(r, '0 results for')
        self.assertContains(r, 'Clear search')

    def test_empty_search_lists_everyone_with_a_count(self):
        r = self.client.get(self.url)
        self.assertContains(r, '3 members')

    def test_pending_members_never_show_up_in_search(self):
        user = User.objects.create_user('ghost', 'g@example.com', 'x-pass-12345')
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.full_name, profile.category, profile.status = 'Ghost Genomics', self.cat, Profile.PENDING
        profile.save()
        self.assertNotIn('Ghost Genomics', self.names(q='genomics'))

    def test_search_only_looks_inside_the_current_category(self):
        other = MemberCategory.objects.get(slug='general-member')
        user = User.objects.create_user('other', 'o@example.com', 'x-pass-12345')
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.full_name, profile.category, profile.status = 'Other Genomics', other, Profile.APPROVED
        profile.research_interests = 'Genomics'
        profile.save()
        self.assertNotIn('Other Genomics', self.names(q='genomics'))

    def test_pages_of_fifty_and_search_kept_in_page_links(self):
        for i in range(55):
            user = User.objects.create(username=f'bulk{i:02d}', email=f'b{i}@example.com')   # no password: fast
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.full_name, profile.category, profile.status = f'Bulk Person {i:02d}', self.cat, Profile.APPROVED
            profile.research_interests = 'Bulk research'
            profile.save()
        r = self.client.get(self.url, {'q': 'bulk'})
        self.assertEqual(len(r.context['members']), 50)
        self.assertContains(r, 'page=2&amp;q=bulk')
        r2 = self.client.get(self.url, {'q': 'bulk', 'page': 2})
        self.assertEqual(len(r2.context['members']), 5)
        self.assertContains(r2, '>51<')                    # numbering continues on page 2

    def test_search_box_has_the_five_fields_in_its_hint(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('name="q"', html)
        self.assertIn('name, designation, department, institution or research interest', html)
