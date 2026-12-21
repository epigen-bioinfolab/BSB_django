import re

import django.core.validators
from django.db import migrations, models

HANDLE_PATTERN = r'^(?=.*[a-z_-])[a-z0-9][a-z0-9_-]{2,29}$'


def align_handles(apps, schema_editor):
    """Give every existing profile the address <username>, replacing old ones like name-2."""
    Profile = apps.get_model('core', 'Profile')
    profiles = list(Profile.objects.select_related('user'))
    wanted = {}
    for p in profiles:
        name = p.user.username.lower()
        if re.match(HANDLE_PATTERN, name):
            wanted[p.pk] = name

    # Free the addresses that are about to change, so renames cannot collide.
    Profile.objects.filter(pk__in=list(wanted)).update(handle=None)

    taken = set(Profile.objects.exclude(handle=None).values_list('handle', flat=True))
    for p in profiles:
        name = wanted.get(p.pk)
        if name and name not in taken:
            Profile.objects.filter(pk=p.pk).update(handle=name)
            taken.add(name)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_profile_handle'),
    ]

    operations = [
        migrations.AlterField(
            model_name='profile',
            name='handle',
            field=models.SlugField(
                blank=True, editable=False, max_length=30, null=True, unique=True,
                verbose_name='profile address',
                error_messages={'unique': 'This address is already taken.'},
                help_text='Always the same as the username (in lowercase). '
                          'It updates by itself when the username changes.',
                validators=[django.core.validators.RegexValidator(
                    HANDLE_PATTERN,
                    'Use 3 to 30 lowercase letters, numbers, hyphens or underscores (not only numbers).')],
            ),
        ),
        migrations.RunPython(align_handles, migrations.RunPython.noop),
    ]
