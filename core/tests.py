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
        return Event.objects.create(title=slug.title(), slug=slug, starts_at=start, **kw)

    def test_upcoming_and_past_are_separated(self):
        self.make('coming', 10)
        self.make('gone', -10)
        r = self.client.get(reverse('core:events'))
        self.assertEqual([e.slug for e in r.context['upcoming']], ['coming'])
        self.assertEqual([e.slug for e in r.context['past']], ['gone'])

    def test_unpublished_event_is_hidden(self):
        self.make('secret', 5, is_published=False)
        self.assertNotContains(self.client.get(reverse('core:events')), 'Secret')
        self.assertEqual(
            self.client.get(reverse('core:event_detail', args=['secret'])).status_code, 404)

    def test_event_in_progress_counts_as_upcoming(self):
        e = self.make('ongoing', -1)
        e.ends_at = timezone.now() + timedelta(days=1)
        e.save()
        self.assertIn(e, Event.objects.upcoming())

    def test_detail_shows_venue_and_register_button_only_when_upcoming(self):
        e = self.make('conf', 5, venue='TSC, DU', registration_link='https://example.com/reg')
        r = self.client.get(e.get_absolute_url())
        self.assertContains(r, 'TSC, DU')
        self.assertContains(r, 'https://example.com/reg')
        old = self.make('old-conf', -5, registration_link='https://example.com/old')
        self.assertNotContains(self.client.get(old.get_absolute_url()), 'https://example.com/old')

    def test_empty_state(self):
        self.assertContains(self.client.get(reverse('core:events')), 'No upcoming events')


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
    'country': 'Bangladesh', 'organization': 'University of Dhaka',
    'designation': 'Lecturer', 'institution': 'University of Dhaka', 'degree': 'Masters',
}


def solve_captcha(client):
    """Read the sum the form asked for from the session."""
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
        self.assertContains(r, 'What is')

    def test_valid_application_is_saved_as_pending(self):
        r = self.submit()
        self.assertRedirects(r, reverse('core:apply_done'))
        app = MembershipApplication.objects.get()
        self.assertEqual(app.status, 'pending')
        self.assertEqual(app.email, 'rahim@example.com')
        self.assertEqual(app.signup_code, '')

    def test_wrong_captcha_is_rejected(self):
        self.client.get(reverse('core:apply'))
        data = dict(APPLICATION, captcha_answer=solve_captcha(self.client) + 1)
        r = self.client.post(reverse('core:apply'), data)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MembershipApplication.objects.count(), 0)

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

    def test_executive_committee_is_a_name_and_designation_table_without_photos(self):
        p = self.member('rahim', 'Dr Rahim', 'executive-committee',
                        committee_role='President', photo='members/secret.jpg')
        html = self.client.get(reverse('core:members', args=['executive-committee'])).content.decode()
        self.assertIn('<th>Designation</th>', html)
        self.assertIn('President', html)
        self.assertIn(f'href="{p.get_absolute_url()}"', html)
        self.assertNotIn('secret.jpg', html)
        self.assertNotIn('<img src="/static/img/team/1.png"', html)

    def test_other_categories_show_names_only(self):
        p = self.member('karim', 'Karim Ali', 'life-member', designation='Professor')
        html = self.client.get(reverse('core:members', args=['life-member'])).content.decode()
        self.assertIn('Karim Ali', html)
        self.assertIn(f'href="{p.get_absolute_url()}"', html)
        self.assertNotIn('<th>Designation</th>', html)
        self.assertNotIn('Professor', html)

    def test_pending_members_are_hidden_and_order_is_respected(self):
        self.member('a', 'Aaa', 'executive-committee', display_order=2, committee_role='Treasurer')
        self.member('b', 'Bbb', 'executive-committee', display_order=1, committee_role='President')
        self.member('c', 'Ccc', 'executive-committee', status=Profile.PENDING)
        r = self.client.get(reverse('core:members', args=['executive-committee']))
        self.assertEqual([m.full_name for m in r.context['members']], ['Bbb', 'Aaa'])

    def test_unknown_category_is_404(self):
        self.assertEqual(self.client.get('/members/nope/').status_code, 404)

    def test_default_categories_exist_in_the_right_order(self):
        names = list(MemberCategory.objects.values_list('name', flat=True))
        self.assertEqual(names, ['Founding Members', 'Advisory Committee', 'Executive Committee',
                                 'Life Members', 'General Members', 'General Members (Student)'])
        self.assertTrue(MemberCategory.objects.get(slug='executive-committee').show_designation)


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

    def test_what_we_do_has_six_linked_cards(self):
        html = self.client.get('/').content.decode()
        self.assertEqual(html.count('class="hm-card"'), 6)
        for title in ('Research Collaboration', 'Training &amp; Workshops', 'Policy &amp; Advocacy'):
            self.assertIn(title, html)

    def test_about_has_three_founding_committee_cards(self):
        html = self.client.get('/about/').content.decode()
        self.assertEqual(html.count('class="fc-card"'), 3)
        self.assertNotIn('img/team/1.png', html)
