from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand
from django.utils.text import slugify

from core.models import Post

# The three articles that used to be typed by hand into index.html
ITEMS = [
    {
        'title': 'Ultragenyx Wins Second Gene Therapy Approval Since August',
        'category': 'Gene Therapy',
        'date': datetime(2026, 9, 18, 9, 0, tzinfo=dt_timezone.utc),
        'image': '1.webp',
        'summary': ('Ultragenyx has secured another gene therapy approval, earning a priority '
                    'review voucher it can sell to fund further rare disease research.'),
    },
    {
        'title': 'Personalized mRNA Cancer Vaccines Face Manufacturing Hurdles',
        'category': 'mRNA Research',
        'date': datetime(2026, 9, 11, 9, 0, tzinfo=dt_timezone.utc),
        'image': '2.jpeg',
        'summary': ('Custom mRNA vaccines are showing promise against cancer, but producing them '
                    'at scale remains a major challenge before wide adoption.'),
    },
    {
        'title': 'Intellia Reports First Positive Phase 3 Results for In Vivo Gene Editing',
        'category': 'Gene Editing',
        'date': datetime(2026, 4, 27, 9, 0, tzinfo=dt_timezone.utc),
        'image': '3.jpeg',
        'summary': ("A single dose of Intellia's CRISPR-based therapy significantly reduced "
                    "hereditary angioedema attacks, and the company has begun a rolling FDA "
                    "submission."),
    },
]


class Command(BaseCommand):
    help = 'Turn the news cards that were typed into index.html into real posts.'

    def handle(self, *args, **options):
        img_dir = settings.BASE_DIR / 'static' / 'img' / 'blog'
        for item in ITEMS:
            post, created = Post.objects.get_or_create(
                slug=slugify(item['title'])[:200],
                defaults={
                    'title': item['title'],
                    'category': item['category'],
                    'summary': item['summary'],
                    'body': item['summary'],   # edit the full text in the admin
                    'published_at': item['date'],
                },
            )
            if created:
                path = img_dir / item['image']
                if path.exists():
                    with open(path, 'rb') as f:
                        post.image.save(item['image'], File(f), save=True)
                else:
                    self.stdout.write(self.style.WARNING(f'  image not found: {path}'))
            self.stdout.write(f"{'created' if created else 'exists '}: {post.title}")
