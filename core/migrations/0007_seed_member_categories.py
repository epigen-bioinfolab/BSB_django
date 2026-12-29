from django.db import migrations

# slug, menu name, order, show Name + Designation table
CATEGORIES = [
    ('founding-member', 'Founding Members', 1, False),
    ('advisory-committee', 'Advisory Committee', 2, True),
    ('executive-committee', 'Executive Committee', 3, True),
    ('life-member', 'Life Members', 4, False),
    ('general-member', 'General Members', 5, False),
    ('general-member-student', 'General Members (Student)', 6, False),
]


def seed(apps, schema_editor):
    Category = apps.get_model('core', 'MemberCategory')

    # An "Executive Member" category made by hand earlier becomes the Executive
    # Committee, so the people already in it are kept.
    legacy = Category.objects.filter(slug='executive-member').first()
    if legacy and not Category.objects.filter(slug='executive-committee').exists():
        legacy.slug = 'executive-committee'
        legacy.save()

    for slug, name, order, show_designation in CATEGORIES:
        cat = Category.objects.filter(slug=slug).first()
        if cat is None:
            if Category.objects.filter(name=name).exists():
                name = f'{name} ({slug})'          # keep names unique
            Category.objects.create(slug=slug, name=name, order=order,
                                    show_designation=show_designation)
            continue
        cat.order = order
        cat.show_designation = show_designation
        if not Category.objects.filter(name=name).exclude(pk=cat.pk).exists():
            cat.name = name
        cat.save()


class Migration(migrations.Migration):
    dependencies = [('core', '0006_membership_applications_committees')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
