from django.db import migrations

ROWS = [('annual-bioinformatics-conference', 'Annual Bioinformatics Conference', 'Our flagship yearly gathering brings together researchers, students, and industry professionals from across the country. The programme includes keynote talks, oral and poster presentations, and panel discussions on genomics, computational biology, and the future of data-driven life science research in Bangladesh.', 'img/activities/1.jpeg'), ('hands-on-genomics-data-analysis-workshop', 'Hands-on Genomics Data Analysis Workshop', 'A practical training programme where participants learn sequence analysis, working with command-line tools, and basic scripting in Python and R. The workshop is designed for beginners and includes guided exercises, sample datasets, and mentor support throughout.', 'img/activities/2.jpeg'), ('guest-lecture-and-seminar-series', 'Guest Lecture and Seminar Series', 'A regular series of talks by national and international scientists on topics such as precision medicine, microbial genomics, and machine learning in biology. Each session ends with an open Q&A, giving students direct access to experienced researchers.', 'img/activities/3.jpeg'), ('university-outreach-and-career-talks', 'University Outreach and Career Talks', 'Visits to universities and colleges to introduce students to bioinformatics as a career path. The sessions cover study options, research opportunities, and open resources, and connect young researchers with mentors in academia and industry.', 'img/activities/4.jpeg')]


def seed(apps, schema_editor):
    Project = apps.get_model('core', 'Project')
    if Project.objects.exists():
        return
    for order, (slug, title, summary, image) in enumerate(ROWS, 1):
        Project.objects.create(slug=slug, title=title, summary=summary,
                               default_image=image, order=order)


class Migration(migrations.Migration):
    dependencies = [('core', '0016_project')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
