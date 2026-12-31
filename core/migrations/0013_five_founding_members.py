from django.db import migrations


def top_up(apps, schema_editor):
    """Add placeholders until the Founding Committee has five entries."""
    Entry = apps.get_model('core', 'CommitteeMember')
    have = Entry.objects.filter(group='founding', is_active=True).count()
    for order in range(have + 1, 6):
        Entry.objects.create(group='founding', name='[Full Name]',
                             designation='Member', order=order)


class Migration(migrations.Migration):
    dependencies = [('core', '0012_activity_galleryphoto_and_more')]
    operations = [migrations.RunPython(top_up, migrations.RunPython.noop)]
