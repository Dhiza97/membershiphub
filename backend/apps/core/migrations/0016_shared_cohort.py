from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0015_program_cohort_program")]

    operations = [
        migrations.AddField(
            model_name="cohort",
            name="is_shared",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="cohort",
            name="participating_branches",
            field=models.ManyToManyField(blank=True, related_name="shared_cohorts", to="core.branch"),
        ),
        migrations.AddField(
            model_name="cohort",
            name="timezone",
            field=models.CharField(blank=True, max_length=64),
        ),
    ]