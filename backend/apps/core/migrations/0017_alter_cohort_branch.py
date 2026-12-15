import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0016_shared_cohort")]

    operations = [
        migrations.AlterField(
            model_name="cohort",
            name="branch",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cohorts", to="core.branch"),
        ),
        migrations.AddConstraint(
            model_name="cohort",
            constraint=models.CheckConstraint(condition=models.Q(is_shared=True) | models.Q(branch__isnull=False), name="cohort_single_branch_required"),
        ),
    ]