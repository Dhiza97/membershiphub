import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0018_shared_question_banks"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(model_name="question", name="question_type", field=models.CharField(choices=[("SINGLE", "Single answer"), ("MULTIPLE", "Multiple answers"), ("WRITTEN", "Written answer")], default="SINGLE", max_length=8)),
        migrations.AlterField(model_name="assessmentquestion", name="question_type_snapshot", field=models.CharField(blank=True, choices=[("SINGLE", "Single answer"), ("MULTIPLE", "Multiple answers"), ("WRITTEN", "Written answer")], max_length=8)),
        migrations.AddField(model_name="question", name="rubric", field=models.JSONField(blank=True, default=list)),
        migrations.AddField(model_name="assessmentquestion", name="rubric_snapshot", field=models.JSONField(blank=True, default=list)),
        migrations.AddField(model_name="assessmentanswer", name="text_answer", field=models.TextField(blank=True)),
        migrations.AddField(model_name="assessmentanswer", name="automatic_points", field=models.DecimalField(blank=True, decimal_places=2, max_digits=7, null=True)),
        migrations.AddField(model_name="assessmentanswer", name="rubric_results", field=models.JSONField(blank=True, default=list)),
        migrations.CreateModel(
            name="AssessmentAnswerOverride",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("previous_points", models.DecimalField(decimal_places=2, max_digits=7)),
                ("new_points", models.DecimalField(decimal_places=2, max_digits=7)),
                ("reason", models.TextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("answer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="overrides", to="core.assessmentanswer")),
                ("changed_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="assessment_overrides", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
    ]