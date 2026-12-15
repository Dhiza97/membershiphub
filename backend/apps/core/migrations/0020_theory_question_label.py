from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0019_written_questions")]

    operations = [
        migrations.AlterField(model_name="question", name="question_type", field=models.CharField(choices=[("SINGLE", "Single answer"), ("MULTIPLE", "Multiple answers"), ("WRITTEN", "Theory (written answer)")], default="SINGLE", max_length=8)),
        migrations.AlterField(model_name="assessmentquestion", name="question_type_snapshot", field=models.CharField(blank=True, choices=[("SINGLE", "Single answer"), ("MULTIPLE", "Multiple answers"), ("WRITTEN", "Theory (written answer)")], max_length=8)),
    ]