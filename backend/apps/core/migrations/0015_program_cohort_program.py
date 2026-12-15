import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models


def assign_membership_program(apps, schema_editor):
    Program = apps.get_model("core", "Program")
    Cohort = apps.get_model("core", "Cohort")
    database = schema_editor.connection.alias
    program, _ = Program.objects.using(database).get_or_create(
        name="Membership Training", branch_id=None,
    )
    Cohort.objects.using(database).filter(program__isnull=True).update(program_id=program.pk)


class Migration(migrations.Migration):
    dependencies = [("core", "0014_notificationpreferences_pushsubscription_and_more")]

    operations = [
        migrations.CreateModel(
            name="Program",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=180)),
                ("description", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("branch", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="programs", to="core.branch")),
            ],
            options={
                "ordering": ("name", "pk"),
                "constraints": [
                    models.UniqueConstraint(django.db.models.functions.text.Lower("name"), "branch", condition=models.Q(branch__isnull=False), name="unique_program_name_per_branch_ci"),
                    models.UniqueConstraint(django.db.models.functions.text.Lower("name"), condition=models.Q(branch__isnull=True), name="unique_global_program_name_ci"),
                ],
            },
        ),
        migrations.AddField(
            model_name="cohort",
            name="program",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cohorts", to="core.program"),
        ),
        migrations.RunPython(assign_membership_program, migrations.RunPython.noop),
    ]