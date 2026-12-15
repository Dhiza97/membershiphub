import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0017_alter_cohort_branch")]

    operations = [
        migrations.AlterField(
            model_name="questionbank",
            name="branch",
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="question_bank", to="core.branch"),
        ),
        migrations.AddField(
            model_name="questionbank",
            name="cohort",
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="question_bank", to="core.cohort"),
        ),
        migrations.AddConstraint(
            model_name="questionbank",
            constraint=models.CheckConstraint(condition=models.Q(branch__isnull=False, cohort__isnull=True) | models.Q(branch__isnull=True, cohort__isnull=False), name="question_bank_one_scope"),
        ),
        migrations.AlterField(
            model_name="assessment",
            name="branch",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="assessments", to="core.branch"),
        ),
    ]