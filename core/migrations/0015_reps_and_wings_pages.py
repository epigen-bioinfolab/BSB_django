from django.db import migrations
from django.db.models import Max


def add_pages(apps, schema_editor):
    Category = apps.get_model('core', 'MemberCategory')
    for slug, name, group in (
            ('institutional-representatives', 'Institutional Representatives', 'reps'),
            ('wings', 'Wings', 'wings')):
        last = Category.objects.aggregate(m=Max('order'))['m'] or 0
        Category.objects.get_or_create(
            slug=slug, defaults={'name': name, 'static_group': group, 'order': last + 1})


class Migration(migrations.Migration):
    dependencies = [('core', '0014_educationwingmember_institutionalrepresentative_and_more')]
    operations = [migrations.RunPython(add_pages, migrations.RunPython.noop)]
