from django.db import migrations

FOUNDING = [('Convener', 1), ('Joint Convener', 2), ('General Secretary', 3)]
EXECUTIVE = [('President', 1), ('Vice-President', 2), ('General Secretary', 3),
             ('Joint Secretary', 4), ('Treasurer', 5)]


def seed(apps, schema_editor):
    Category = apps.get_model('core', 'MemberCategory')
    Entry = apps.get_model('core', 'CommitteeMember')

    # These two category pages now show typed-in entries.
    Category.objects.filter(slug='founding-member').update(static_group='founding')
    Category.objects.filter(slug='executive-committee').update(static_group='executive')

    # Placeholder lines to replace in the admin (only when nothing is there yet).
    if not Entry.objects.exists():
        for group, rows in (('founding', FOUNDING), ('executive', EXECUTIVE)):
            for designation, order in rows:
                Entry.objects.create(group=group, name='[Full Name]',
                                     designation=designation, order=order)


class Migration(migrations.Migration):
    dependencies = [('core', '0008_committee_entries')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
