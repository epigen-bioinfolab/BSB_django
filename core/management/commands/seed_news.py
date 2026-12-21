from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.text import slugify

from core.models import Post

TITLES = [
    ('Annual Bioinformatics Conference announced', 'Events'),
    ('New workshop on genome data analysis', 'Workshops'),
    ('BSB signs research collaboration agreement', 'Collaboration'),
    ('Call for papers: Bioinformatics Bangladesh 2026', 'Publications'),
    ('Public awareness session held in Dhaka', 'Outreach'),
    ('Newsletter: Quarter highlights', 'Newsletter'),
    ('Seminar recap: Machine learning in biology', 'Seminars'),
    ('Welcome to our new life members', 'Members'),
    ('Notice: Executive committee meeting', 'Notice'),
]


class Command(BaseCommand):
    help = 'Create sample news posts for testing (safe to run more than once).'

    def handle(self, *args, **options):
        now = timezone.now()
        created = 0
        for i, (title, category) in enumerate(TITLES):
            _, was_created = Post.objects.get_or_create(
                slug=slugify(title),
                defaults={
                    'title': title,
                    'category': category,
                    'summary': 'Sed do eiusmod tempor incididunt ut labore. Lorem ipsum dolor sit amet, consectetur elit.',
                    'body': ('Lorem ipsum dolor sit amet, consectetur adipiscing elit. '
                             'Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.\n\n'
                             'Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris '
                             'nisi ut aliquip ex ea commodo consequat.'),
                    'published_at': now - timedelta(days=i),
                },
            )
            created += was_created
        self.stdout.write(self.style.SUCCESS(f'{created} sample posts created.'))
