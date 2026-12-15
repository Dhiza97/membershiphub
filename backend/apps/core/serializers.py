from decimal import Decimal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from rest_framework import serializers

from apps.accounts.models import User
from .grading import normalize_answer

from .models import (
    Branch,
    Cohort,
    Program,
    CurriculumAssignment,
    Curriculum,
    CurriculumLesson,
    CurriculumObjective,
    CurriculumTopic,
    CurriculumVersion,
    Enrollment,
    GraduationRequirements,
    LearningMaterial,
    Notification,
    NotificationPreferences,
    Session,
    SessionAssignment,
    Attendance,
    Assessment,
    AssessmentAnswer,
    AssessmentAttempt,
    AssessmentQuestion,
    Question,
    QuestionBank,
    QuestionOption,
    Certificate,
)


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = (
            "id",
            "name",
            "timezone",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError("Branch name cannot be blank.")
        queryset = Branch.objects.filter(name__iexact=name)
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError("A branch with this name already exists.")
        return name

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise serializers.ValidationError("Enter a valid IANA timezone.") from error
        return value


class ProgramSerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), required=False, allow_null=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True, allow_null=True)

    class Meta:
        model = Program
        fields = ("id", "name", "description", "branch", "branch_name", "is_active", "created_at", "updated_at")
        read_only_fields = ("id", "branch_name", "created_at", "updated_at")

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError("Program name cannot be blank.")
        return name

    def validate(self, attrs):
        actor = self.context["request"].user
        current_branch = self.instance.branch if self.instance else None
        branch = attrs.get("branch", current_branch)
        if actor.is_branch_admin():
            if actor.branch is None or not actor.branch.is_active:
                raise serializers.ValidationError("The Branch Admin needs an active assigned branch.")
            if self.instance and current_branch != actor.branch:
                raise serializers.ValidationError({"branch": "Branch Admins cannot edit global or other branches' programs."})
            if "branch" in attrs and branch != actor.branch:
                raise serializers.ValidationError({"branch": "Branch Admins can only manage programs in their assigned branch."})
            branch = actor.branch
            attrs["branch"] = branch
        if self.instance and branch != current_branch:
            raise serializers.ValidationError({"branch": "A program's ownership cannot be changed."})
        if self.instance is None and branch is not None and not branch.is_active:
            raise serializers.ValidationError({"branch": "Programs cannot be created for inactive branches."})
        duplicate = Program.objects.filter(branch=branch, name__iexact=attrs.get("name", self.instance.name if self.instance else ""))
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError({"name": "A program with this name already exists in this scope."})
        return attrs


class CurriculumSerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), required=False)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    latest_version_number = serializers.SerializerMethodField()

    class Meta:
        model = Curriculum
        fields = (
            "id",
            "branch",
            "branch_name",
            "name",
            "description",
            "is_active",
            "latest_version_number",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch_name", "latest_version_number", "created_at", "updated_at")

    def get_latest_version_number(self, obj):
        latest = obj.versions.order_by("-version_number").first()
        return latest.version_number if latest else None

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError("Curriculum name cannot be blank.")
        return name

    def validate(self, attrs):
        actor = self.context["request"].user
        creating = self.instance is None
        current_branch = self.instance.branch if self.instance else None
        branch = attrs.get("branch", current_branch)

        if actor.is_branch_admin():
            assigned_branch = actor.branch
            if assigned_branch is None or not assigned_branch.is_active:
                raise serializers.ValidationError("The Branch Admin needs an active assigned branch.")
            if branch is not None and branch.pk != assigned_branch.pk:
                raise serializers.ValidationError({
                    "branch": "Branch Admins can only manage curricula in their assigned branch."
                })
            if creating:
                attrs["branch"] = assigned_branch
            else:
                attrs.pop("branch", None)
        elif creating and branch is None:
            raise serializers.ValidationError({"branch": "A branch is required."})
        elif not creating and branch is not None and branch.pk != current_branch.pk:
            raise serializers.ValidationError({"branch": "A curriculum cannot be moved to another branch."})

        target_branch = attrs.get("branch", current_branch)
        if target_branch is not None:
            duplicate = Curriculum.objects.filter(branch=target_branch, name__iexact=attrs.get("name", self.instance.name if self.instance else ""))
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError({"name": "A curriculum with this name already exists in this branch."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        curriculum = Curriculum.objects.create(**validated_data)
        CurriculumVersion.objects.create(
            curriculum=curriculum,
            version_number=1,
            created_by=self.context["request"].user,
        )
        return curriculum


class CurriculumAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CurriculumAssignment
        fields = ("id", "title", "instructions", "due_date", "is_active", "created_at", "updated_at")
        read_only_fields = ("id", "is_active", "created_at", "updated_at")

    def validate_title(self, value):
        title = value.strip()
        if not title:
            raise serializers.ValidationError("Assignment title cannot be blank.")
        return title


class CurriculumMaterialInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=180)
    url = serializers.URLField(max_length=500)
    material_type = serializers.ChoiceField(choices=LearningMaterial.Type.choices, default=LearningMaterial.Type.OTHER)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True)
    position = serializers.IntegerField(min_value=0, required=False, default=0)


class CurriculumLessonInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=180)
    description = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    position = serializers.IntegerField(min_value=0, required=False, default=0)
    materials = CurriculumMaterialInputSerializer(many=True, required=False, default=list)


class CurriculumObjectiveInputSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=500)
    position = serializers.IntegerField(min_value=0, required=False, default=0)


class CurriculumTopicInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=180)
    description = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    position = serializers.IntegerField(min_value=0, required=False, default=0)
    objectives = CurriculumObjectiveInputSerializer(many=True, required=False, default=list)
    lessons = CurriculumLessonInputSerializer(many=True, required=False, default=list)


class CurriculumMaterialSerializer(serializers.ModelSerializer):
    class Meta:
        model = LearningMaterial
        fields = ("id", "title", "url", "material_type", "description", "position")


class CurriculumLessonSerializer(serializers.ModelSerializer):
    materials = CurriculumMaterialSerializer(many=True, read_only=True)

    class Meta:
        model = CurriculumLesson
        fields = ("id", "title", "description", "notes", "position", "materials")


class CurriculumObjectiveSerializer(serializers.ModelSerializer):
    class Meta:
        model = CurriculumObjective
        fields = ("id", "text", "position")


class CurriculumTopicSerializer(serializers.ModelSerializer):
    objectives = CurriculumObjectiveSerializer(many=True, read_only=True)
    lessons = CurriculumLessonSerializer(many=True, read_only=True)

    class Meta:
        model = CurriculumTopic
        fields = ("id", "title", "description", "notes", "position", "is_active", "objectives", "lessons")
        read_only_fields = ("id", "is_active")


class CurriculumVersionSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = CurriculumVersion
        fields = ("id", "version_number", "status", "change_note", "created_at", "published_at")


class CurriculumVersionDetailSerializer(CurriculumVersionSummarySerializer):
    topics = CurriculumTopicSerializer(many=True, read_only=True)

    class Meta(CurriculumVersionSummarySerializer.Meta):
        fields = CurriculumVersionSummarySerializer.Meta.fields + ("topics",)


class CurriculumVersionDraftSerializer(serializers.ModelSerializer):
    topics = CurriculumTopicInputSerializer(many=True, required=False)

    class Meta:
        model = CurriculumVersion
        fields = ("change_note", "topics")

    def validate(self, attrs):
        if self.instance.status != CurriculumVersion.Status.DRAFT:
            raise serializers.ValidationError("Published curriculum versions are immutable. Create a new draft version to edit.")
        return attrs

    def update(self, instance, validated_data):
        topics_data = validated_data.pop("topics", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()

        if topics_data is not None:
            instance.topics.all().delete()
            for topic_data in topics_data:
                objectives = topic_data.pop("objectives", [])
                lessons = topic_data.pop("lessons", [])
                topic = CurriculumTopic.objects.create(version=instance, **topic_data)
                for objective in objectives:
                    CurriculumObjective.objects.create(topic=topic, **objective)
                for lesson_data in lessons:
                    materials = lesson_data.pop("materials", [])
                    lesson = CurriculumLesson.objects.create(topic=topic, **lesson_data)
                    for material in materials:
                        LearningMaterial.objects.create(lesson=lesson, **material)
        return instance


class CohortSerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(),
        required=False,
        allow_null=True,
    )
    instructor = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False,
        allow_null=True,
    )
    program = serializers.PrimaryKeyRelatedField(queryset=Program.objects.all(), required=False, allow_null=True)
    participating_branches = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.filter(is_active=True), many=True, required=False,
    )
    participating_branch_details = serializers.SerializerMethodField()
    program_name = serializers.CharField(source="program.name", read_only=True, allow_null=True)
    curriculum_version = serializers.PrimaryKeyRelatedField(
        queryset=CurriculumVersion.objects.filter(
            status=CurriculumVersion.Status.PUBLISHED,
            curriculum__is_active=True,
        ),
        required=False,
        allow_null=True,
    )
    curriculum = serializers.PrimaryKeyRelatedField(
        queryset=Curriculum.objects.all(),
        required=False,
        allow_null=True,
    )
    branch_name = serializers.CharField(source="branch.name", read_only=True, allow_null=True)
    instructor_name = serializers.SerializerMethodField()
    curriculum_name = serializers.SerializerMethodField()
    curriculum_title = serializers.SerializerMethodField()
    curriculum_note = serializers.SerializerMethodField()
    curriculum_snapshot = serializers.JSONField(read_only=True)
    curriculum_snapshot_at = serializers.DateTimeField(read_only=True)
    students = serializers.SerializerMethodField()
    student_count = serializers.SerializerMethodField()

    class Meta:
        model = Cohort
        fields = (
            "id",
            "branch",
            "branch_name",
            "is_shared",
            "participating_branches",
            "participating_branch_details",
            "timezone",
            "program",
            "program_name",
            "name",
            "description",
            "start_date",
            "end_date",
            "status",
            "instructor",
            "instructor_name",
            "curriculum",
            "curriculum_version",
            "curriculum_name",
            "curriculum_title",
            "curriculum_note",
            "curriculum_snapshot",
            "curriculum_snapshot_at",
            "students",
            "student_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "branch_name",
            "participating_branch_details",
            "program_name",
            "instructor_name",
            "curriculum_name",
            "curriculum_title",
            "curriculum_note",
            "curriculum_snapshot",
            "curriculum_snapshot_at",
            "students",
            "student_count",
            "created_at",
            "updated_at",
        )

    def get_instructor_name(self, obj):
        if obj.instructor is None:
            return None
        return obj.instructor.get_full_name() or obj.instructor.username

    def get_participating_branch_details(self, obj):
        return [{"id": branch.pk, "name": branch.name} for branch in obj.participating_branches.all()]

    def get_curriculum_name(self, obj):
        version = obj.curriculum_version
        if version is None:
            return None
        return f"{version.curriculum.name} v{version.version_number}"

    def get_curriculum_title(self, obj):
        curriculum = obj.curriculum or (obj.curriculum_version.curriculum if obj.curriculum_version else None)
        return curriculum.name if curriculum else None

    def get_curriculum_note(self, obj):
        curriculum = obj.curriculum or (obj.curriculum_version.curriculum if obj.curriculum_version else None)
        if curriculum:
            return curriculum.description
        return (obj.curriculum_snapshot or {}).get("curriculum_note", "")

    def get_students(self, obj):
        return [
            {
                "id": enrollment.student_id,
                "username": enrollment.student.username,
                "first_name": enrollment.student.first_name,
                "last_name": enrollment.student.last_name,
                "branch": enrollment.student.branch_id,
            }
            for enrollment in obj.enrollments.all()
        ]

    def get_student_count(self, obj):
        return len(obj.enrollments.all())

    def validate_name(self, value):
        return value.strip()

    def validate(self, attrs):
        request = self.context["request"]
        actor = request.user
        creating = self.instance is None
        current_branch = self.instance.branch if self.instance else None
        branch = attrs.get("branch", current_branch)
        is_shared = attrs.get("is_shared", self.instance.is_shared if self.instance else False)

        if actor.is_branch_admin():
            assigned_branch = actor.branch
            if assigned_branch is None or not assigned_branch.is_active:
                raise serializers.ValidationError("The Branch Admin needs an active assigned branch.")
            if branch is not None and branch.pk != assigned_branch.pk:
                raise serializers.ValidationError({
                    "branch": "Branch Admins can only manage cohorts in their assigned branch."
                })
            if creating:
                attrs["branch"] = assigned_branch
                branch = assigned_branch
            else:
                attrs.pop("branch", None)
                branch = current_branch
        elif creating and is_shared:
            if branch is not None:
                raise serializers.ValidationError({"branch": "A shared cohort does not have a host branch."})
            attrs["branch"] = None
        elif creating:
            if branch is None:
                raise serializers.ValidationError({"branch": "A branch is required."})
            if not branch.is_active:
                raise serializers.ValidationError({"branch": "Cohorts cannot be created for inactive branches."})
            attrs["branch"] = branch
        elif branch != current_branch:
            raise serializers.ValidationError({
                "branch": "A cohort cannot be moved to another branch."
            })

        program = attrs.get("program", self.instance.program if self.instance else None)
        if program is not None:
            if program.branch_id is not None and program.branch_id != (branch.pk if branch else None):
                raise serializers.ValidationError({"program": "Choose a global program or one from this branch."})
            if not program.is_active and (self.instance is None or program.pk != self.instance.program_id):
                raise serializers.ValidationError({"program": "Choose an active program."})
        if self.instance and self.instance.status != Cohort.Status.DRAFT and program != self.instance.program:
            raise serializers.ValidationError({"program": "A cohort's program cannot change after it leaves Draft."})

        selected_branches = attrs.get("participating_branches")
        if self.instance:
            if is_shared != self.instance.is_shared:
                raise serializers.ValidationError({"is_shared": "A cohort's sharing scope cannot be changed after creation."})
            if selected_branches is not None and {item.pk for item in selected_branches} != set(self.instance.participating_branches.values_list("pk", flat=True)):
                raise serializers.ValidationError({"participating_branches": "Participating branches cannot be changed after creation."})
            if is_shared and attrs.get("timezone", self.instance.timezone) != self.instance.timezone:
                raise serializers.ValidationError({"timezone": "A shared cohort's timezone cannot be changed after creation."})
        if is_shared:
            if not actor.is_super_admin() and creating:
                raise serializers.ValidationError({"is_shared": "Only Super Admins can create shared cohorts."})
            if program is None or program.branch_id is not None:
                raise serializers.ValidationError({"program": "A shared cohort requires an organization-wide program."})
            if creating and (selected_branches is None or len({item.pk for item in selected_branches}) < 2):
                raise serializers.ValidationError({"participating_branches": "Select at least two active branches."})
            cohort_timezone = attrs.get("timezone", self.instance.timezone if self.instance else "")
            try:
                ZoneInfo(cohort_timezone)
            except (ValueError, ZoneInfoNotFoundError) as error:
                raise serializers.ValidationError({"timezone": "Enter a valid IANA timezone."}) from error
        elif selected_branches:
            raise serializers.ValidationError({"participating_branches": "Participating branches are only available for shared cohorts."})

        if creating:
            existing_names = Cohort.objects.filter(is_shared=is_shared, program=program, name__iexact=attrs.get("name", "")) if is_shared else Cohort.objects.filter(branch=branch, name__iexact=attrs.get("name", ""))
        else:
            existing_names = Cohort.objects.filter(is_shared=True, program=program, name__iexact=attrs.get("name", self.instance.name)) if is_shared else Cohort.objects.filter(branch=current_branch, name__iexact=attrs.get("name", self.instance.name))
            existing_names = existing_names.exclude(pk=self.instance.pk)
        if existing_names.exists():
            raise serializers.ValidationError({"name": "A cohort with this name already exists in this branch."})

        instructor = attrs.get("instructor", self.instance.instructor if self.instance else None)
        if instructor is not None:
            if instructor.application_role != User.ApplicationRole.INSTRUCTOR:
                raise serializers.ValidationError({"instructor": "The assigned user must be an Instructor."})
            if is_shared:
                branch_ids = {item.pk for item in selected_branches} if selected_branches is not None else set(self.instance.participating_branches.values_list("pk", flat=True))
                if instructor.branch_id not in branch_ids:
                    raise serializers.ValidationError({"instructor": "The Instructor must belong to a participating branch."})
            elif instructor.branch_id != branch.pk:
                raise serializers.ValidationError({"instructor": "The Instructor must belong to this branch."})
            if not instructor.is_active:
                raise serializers.ValidationError({"instructor": "Inactive users cannot be assigned."})

        curriculum_version = attrs.get(
            "curriculum_version",
            self.instance.curriculum_version if self.instance else None,
        )
        curriculum = attrs.get("curriculum", self.instance.curriculum if self.instance else None)
        if curriculum_version is not None:
            if branch is None or curriculum_version.curriculum.branch_id != branch.pk:
                raise serializers.ValidationError({"curriculum_version": "Choose a curriculum from this branch."})
            if curriculum_version.status != CurriculumVersion.Status.PUBLISHED:
                raise serializers.ValidationError({"curriculum_version": "Choose a published curriculum version."})
            if (
                self.instance is not None
                and self.instance.curriculum_snapshot is not None
                and curriculum_version.pk != self.instance.curriculum_version_id
            ):
                raise serializers.ValidationError({
                    "curriculum_version": "A cohort's curriculum cannot change after its snapshot is created."
                })
            if curriculum is None:
                curriculum = curriculum_version.curriculum
                attrs["curriculum"] = curriculum
            elif curriculum.pk != curriculum_version.curriculum_id:
                raise serializers.ValidationError({"curriculum": "Choose the same curriculum as the assigned version."})
        elif self.instance and self.instance.curriculum_version and curriculum is None:
            curriculum = self.instance.curriculum_version.curriculum
        if curriculum is not None:
            if branch is None or curriculum.branch_id != branch.pk:
                raise serializers.ValidationError({"curriculum": "Choose a curriculum from this branch."})
            current_curriculum = self.instance.curriculum if self.instance else None
            if self.instance and current_curriculum is None and self.instance.curriculum_version:
                current_curriculum = self.instance.curriculum_version.curriculum
            if (
                self.instance is not None
                and self.instance.curriculum_snapshot is not None
                and current_curriculum is not None
                and curriculum.pk != current_curriculum.pk
            ):
                raise serializers.ValidationError({"curriculum": "A cohort's curriculum cannot change after its snapshot is created."})

        name = attrs.get("name", self.instance.name if self.instance else "")
        description = attrs.get("description", self.instance.description if self.instance else "")
        start_date = attrs.get("start_date", self.instance.start_date if self.instance else None)
        end_date = attrs.get("end_date", self.instance.end_date if self.instance else None)
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError({"end_date": "The end date must be on or after the start date."})

        status = attrs.get("status", self.instance.status if self.instance else Cohort.Status.DRAFT)
        if status == Cohort.Status.READY:
            errors = {}
            if not name.strip():
                errors["name"] = "A cohort name is required before a cohort can be Ready."
            if not description.strip():
                errors["description"] = "A description is required before a cohort can be Ready."
            if start_date is None:
                errors["start_date"] = "A start date is required before a cohort can be Ready."
            if end_date is None:
                errors["end_date"] = "An end date is required before a cohort can be Ready."
            if instructor is None:
                errors["instructor"] = "An Instructor must be assigned before a cohort can be Ready."
            has_students = (
                self.instance.enrollments.exists()
                if self.instance is not None
                else False
            )
            if not has_students:
                errors["students"] = "At least one student must be enrolled before a cohort can be Ready."
            if errors:
                raise serializers.ValidationError(errors)

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        participating_branches = validated_data.pop("participating_branches", [])
        cohort = Cohort.objects.create(**validated_data)
        if participating_branches:
            cohort.participating_branches.set(participating_branches)
        return cohort

    @transaction.atomic
    def update(self, instance, validated_data):
        validated_data.pop("participating_branches", None)
        return super().update(instance, validated_data)


class CohortFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Cohort.Status.choices, required=False)
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(),
        required=False,
    )
    instructor = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False,
    )
    search = serializers.CharField(required=False, allow_blank=True)
    start_date_after = serializers.DateField(required=False)
    start_date_before = serializers.DateField(required=False)

    def validate(self, attrs):
        start_after = attrs.get("start_date_after")
        start_before = attrs.get("start_date_before")
        if start_after and start_before and start_before < start_after:
            raise serializers.ValidationError({
                "start_date_before": "The upper date bound must be on or after the lower date bound."
            })
        return attrs


class EnrollmentSerializer(serializers.ModelSerializer):
    student = serializers.SerializerMethodField()

    class Meta:
        model = Enrollment
        fields = ("id", "student", "created_at")
        read_only_fields = fields

    def get_student(self, obj):
        return {
            "id": obj.student_id,
            "username": obj.student.username,
            "first_name": obj.student.first_name,
            "last_name": obj.student.last_name,
        }


class EnrollmentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Enrollment
        fields = ("student",)

    def validate_student(self, student):
        cohort = self.context["cohort"]
        if student.application_role != User.ApplicationRole.STUDENT:
            raise serializers.ValidationError("Only Students can be enrolled in a cohort.")
        allowed_branch = (
            cohort.participating_branches.filter(pk=student.branch_id).exists()
            if cohort.is_shared else student.branch_id == cohort.branch_id
        )
        if not allowed_branch:
            raise serializers.ValidationError("Students can only enroll in cohorts in their branch.")
        if cohort.enrollments.filter(student=student).exists():
            raise serializers.ValidationError("This Student is already enrolled in the cohort.")
        return student

    def create(self, validated_data):
        return Enrollment.objects.create(
            cohort=self.context["cohort"],
            **validated_data,
        )


class NotificationSerializer(serializers.ModelSerializer):
    cohort_name = serializers.CharField(source="cohort.name", read_only=True)

    class Meta:
        model = Notification
        fields = ("id", "cohort", "cohort_name", "session", "kind", "title", "message", "created_at", "read_at")
        read_only_fields = fields


class NotificationMessageSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=180)
    message = serializers.CharField(max_length=4000)


class NotificationPreferencesSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreferences
        fields = ("messages_enabled", "reminders_enabled", "push_enabled")


class PushSubscriptionSerializer(serializers.Serializer):
    endpoint = serializers.URLField(max_length=2048)
    keys = serializers.DictField(child=serializers.CharField(max_length=255))

    def validate_endpoint(self, value):
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        allowed = host in {"fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"} or host.endswith(".push.apple.com")
        if parsed.scheme != "https" or not allowed or parsed.username or parsed.password or parsed.port not in (None, 443):
            raise serializers.ValidationError("Choose a supported HTTPS browser push endpoint.")
        return value

    def validate_keys(self, value):
        if not value.get("p256dh") or not value.get("auth"):
            raise serializers.ValidationError("Browser push encryption keys are required.")
        return value


class SessionAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SessionAssignment
        fields = ("id", "title", "instructions", "due_date", "is_active", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")


class SessionSerializer(serializers.ModelSerializer):
    timezone = serializers.CharField(source="cohort.schedule_timezone", read_only=True)
    assignments = SessionAssignmentSerializer(many=True, read_only=True)

    class Meta:
        model = Session
        fields = (
            "id",
            "cohort",
            "title",
            "description",
            "teaching_note",
            "assignments",
            "date",
            "start_time",
            "end_time",
            "timezone",
            "status",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "cohort", "timezone", "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        cohort = self.context.get("cohort", self.instance.cohort if self.instance else None)
        session_date = attrs.get("date", self.instance.date if self.instance else None)
        start_time = attrs.get("start_time", self.instance.start_time if self.instance else None)
        end_time = attrs.get("end_time", self.instance.end_time if self.instance else None)
        status = attrs.get("status", self.instance.status if self.instance else Session.Status.SCHEDULED)
        if (
            self.instance is not None
            and self.instance.status == Session.Status.CANCELLED
            and status != Session.Status.CANCELLED
        ):
            raise serializers.ValidationError({"status": "Cancelled sessions cannot be reopened."})
        if start_time and end_time and end_time <= start_time:
            raise serializers.ValidationError({"end_time": "The end time must be after the start time."})
        if cohort is not None and session_date is not None:
            if cohort.start_date and session_date < cohort.start_date:
                raise serializers.ValidationError({"date": "A session cannot be before the cohort start date."})
            if cohort.end_date and session_date > cohort.end_date:
                raise serializers.ValidationError({"date": "A session cannot be after the cohort end date."})
        return attrs

    def create(self, validated_data):
        return Session.objects.create(
            cohort=self.context["cohort"],
            created_by=self.context["request"].user,
            **validated_data,
        )


class AttendanceSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    student_username = serializers.CharField(source="student.username", read_only=True)

    class Meta:
        model = Attendance
        fields = ("id", "student", "student_name", "student_username", "status", "note", "marked_by", "updated_at")
        read_only_fields = fields

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.username


class AttendanceCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attendance
        fields = ("student", "status", "note")
        extra_kwargs = {"note": {"required": False, "allow_blank": True}}

    def validate(self, attrs):
        session = self.context["session"]
        student = attrs["student"]
        if session.status == Session.Status.CANCELLED:
            raise serializers.ValidationError({"session": "Attendance cannot be recorded for a cancelled session."})
        if not Enrollment.objects.filter(cohort=session.cohort, student=student).exists():
            raise serializers.ValidationError({"student": "Only students enrolled in this cohort can have attendance records."})
        if Attendance.objects.filter(session=session, student=student).exists():
            raise serializers.ValidationError({"student": "Attendance has already been recorded for this student."})
        return attrs

    def create(self, validated_data):
        return Attendance.objects.create(
            session=self.context["session"],
            marked_by=self.context["request"].user,
            **validated_data,
        )


class AttendanceUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attendance
        fields = ("status", "note")
        extra_kwargs = {"note": {"required": False, "allow_blank": True}}

    def validate(self, attrs):
        if self.instance.session.status == Session.Status.CANCELLED:
            raise serializers.ValidationError({"session": "Attendance for cancelled sessions is locked."})
        return attrs


class QuestionOptionInputSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuestionOption
        fields = ("id", "text", "position", "is_correct")
        read_only_fields = ("id",)


class RubricCriterionSerializer(serializers.Serializer):
    phrase = serializers.CharField(max_length=200)
    weight = serializers.DecimalField(max_digits=7, decimal_places=2, min_value=Decimal("0.01"))

class ScoreOverrideSerializer(serializers.Serializer):
    new_points = serializers.DecimalField(max_digits=7, decimal_places=2, min_value=Decimal("0.00"))
    reason = serializers.CharField(max_length=1000)



class QuestionBankQuestionSerializer(serializers.ModelSerializer):
    options = QuestionOptionInputSerializer(many=True, required=False)
    rubric = RubricCriterionSerializer(many=True, required=False)
    branch = serializers.IntegerField(source="bank.branch_id", read_only=True, allow_null=True)
    cohort = serializers.IntegerField(source="bank.cohort_id", read_only=True, allow_null=True)

    class Meta:
        model = Question
        fields = (
            "id",
            "branch",
            "cohort",
            "question_type",
            "prompt",
            "explanation",
            "rubric",
            "options",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "branch", "cohort", "created_at", "updated_at")

    def validate(self, attrs):
        question_type = attrs.get("question_type", self.instance.question_type if self.instance else Question.Type.SINGLE)
        options = attrs.get("options")
        rubric = attrs.get("rubric", self.instance.rubric if self.instance else [])
        if question_type == Question.Type.WRITTEN:
            if not rubric or len(rubric) > 40:
                raise serializers.ValidationError({"rubric": "Provide between 1 and 40 weighted phrases."})
            phrases = [normalize_answer(item["phrase"]) for item in rubric]
            if len(set(phrases)) != len(phrases):
                raise serializers.ValidationError({"rubric": "Each rubric phrase must be unique."})
            if options:
                raise serializers.ValidationError({"options": "Written questions cannot have answer options."})
            attrs["rubric"] = [{"phrase": item["phrase"].strip(), "weight": str(item["weight"])} for item in rubric]
            attrs["options"] = []
            return attrs
        if rubric:
            raise serializers.ValidationError({"rubric": "Rubrics are only available for written questions."})
        if options is None and self.instance is not None:
            options = [
                {"text": option.text, "is_correct": option.is_correct, "position": option.position}
                for option in QuestionOption.objects.filter(question=self.instance)
            ]
        if options is None or len(options) < 2:
            raise serializers.ValidationError({"options": "A multiple-choice question needs at least two answer options."})
        if any(not option["text"].strip() for option in options):
            raise serializers.ValidationError({"options": "Answer option text cannot be blank."})
        correct_count = sum(bool(option.get("is_correct", False)) for option in options)
        if question_type == Question.Type.SINGLE and correct_count != 1:
            raise serializers.ValidationError({"options": "Single-answer questions need exactly one correct option."})
        if question_type == Question.Type.MULTIPLE and correct_count < 1:
            raise serializers.ValidationError({"options": "Select at least one correct option."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        options = validated_data.pop("options", [])
        question = Question.objects.create(
            bank=self.context["bank"],
            created_by=self.context["request"].user,
            **validated_data,
        )
        self._replace_options(question, options)
        return question

    @transaction.atomic
    def update(self, instance, validated_data):
        options = validated_data.pop("options", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        if options is not None:
            self._replace_options(instance, options)
        return instance

    def _replace_options(self, question, options):
        QuestionOption.objects.filter(question=question).delete()
        for position, option in enumerate(options):
            option.pop("id", None)
            option["position"] = position
            QuestionOption.objects.create(question=question, **option)


class AssessmentQuestionInputSerializer(serializers.Serializer):
    question = serializers.PrimaryKeyRelatedField(queryset=Question.objects.filter(is_active=True))
    points = serializers.DecimalField(max_digits=7, decimal_places=2, min_value=Decimal("0.01"), default=Decimal("1.00"))
    position = serializers.IntegerField(min_value=0, required=False)
    time_limit_seconds = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class AssessmentQuestionAdminSerializer(serializers.ModelSerializer):
    prompt = serializers.SerializerMethodField()
    question_type = serializers.SerializerMethodField()
    options = serializers.SerializerMethodField()
    correct_option_ids = serializers.SerializerMethodField()
    explanation = serializers.SerializerMethodField()
    rubric = serializers.SerializerMethodField()

    class Meta:
        model = AssessmentQuestion
        fields = (
            "id",
            "question",
            "prompt",
            "question_type",
            "options",
            "correct_option_ids",
            "explanation",
            "rubric",
            "points",
            "position",
            "time_limit_seconds",
        )

    def get_prompt(self, obj):
        return obj.prompt_snapshot or obj.question.prompt

    def get_question_type(self, obj):
        return obj.question_type_snapshot or obj.question.question_type

    def get_options(self, obj):
        if obj.prompt_snapshot:
            return obj.options_snapshot
        return [
            {"id": option.pk, "text": option.text}
            for option in QuestionOption.objects.filter(question=obj.question)
        ]

    def get_correct_option_ids(self, obj):
        if obj.prompt_snapshot:
            return obj.correct_option_ids_snapshot
        return list(QuestionOption.objects.filter(question=obj.question, is_correct=True).values_list("id", flat=True))

    def get_explanation(self, obj):
        return obj.explanation_snapshot if obj.prompt_snapshot else obj.question.explanation

    def get_rubric(self, obj):
        return obj.rubric_snapshot if obj.prompt_snapshot else obj.question.rubric


class AssessmentSerializer(serializers.ModelSerializer):
    assessment_type = serializers.ChoiceField(
        choices=((Assessment.Type.QUIZ, "Quiz"), (Assessment.Type.EXAM, "Examination")), required=False,
    )
    questions = AssessmentQuestionInputSerializer(many=True, required=False, write_only=True)
    question_details = AssessmentQuestionAdminSerializer(source="assessment_questions", many=True, read_only=True)
    cohort_name = serializers.CharField(source="cohort.name", read_only=True)
    curriculum_topic_title = serializers.CharField(source="curriculum_topic.title", read_only=True)
    attempt_count = serializers.SerializerMethodField()

    class Meta:
        model = Assessment
        fields = (
            "id",
            "branch",
            "cohort",
            "cohort_name",
            "session",
            "curriculum_topic",
            "curriculum_topic_title",
            "title",
            "description",
            "assessment_type",
            "status",
            "timing_mode",
            "duration_seconds",
            "attempt_limit",
            "deadline_at",
            "results_released",
            "questions",
            "question_details",
            "attempt_count",
            "published_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "branch",
            "cohort_name",
            "curriculum_topic_title",
            "status",
            "results_released",
            "question_details",
            "attempt_count",
            "published_at",
            "created_at",
            "updated_at",
        )

    def get_attempt_count(self, obj):
        return AssessmentAttempt.objects.filter(assessment=obj).count()

    def validate(self, attrs):
        actor = self.context["request"].user
        cohort = attrs.get("cohort", self.instance.cohort if self.instance else None)
        topic = attrs.get("curriculum_topic", self.instance.curriculum_topic if self.instance else None)
        session = attrs.get("session", self.instance.session if self.instance else None)
        branch = cohort.branch if cohort else topic.version.curriculum.branch if topic else None
        if (cohort is None) == (topic is None):
            raise serializers.ValidationError({"cohort": "Choose exactly one cohort or curriculum topic."})
        if branch is None and not (cohort is not None and cohort.is_shared):
            raise serializers.ValidationError({"cohort": "Assessment needs a valid cohort or curriculum topic."})
        if session is not None and (cohort is None or session.cohort_id != cohort.pk):
            raise serializers.ValidationError({"session": "The session must belong to the selected cohort."})
        if actor.is_branch_admin() and (branch is None or actor.branch_id != branch.pk or (cohort is not None and cohort.is_shared)):
            raise serializers.ValidationError("Branch Admins can only manage assessments in their branch's non-shared cohorts.")
        if actor.application_role == User.ApplicationRole.INSTRUCTOR:
            if not (cohort is not None and cohort.is_shared) and (branch is None or actor.branch_id != branch.pk):
                raise serializers.ValidationError("Instructors can only manage assessments in their branch.")
            if cohort is not None and cohort.instructor_id != actor.pk:
                raise serializers.ValidationError("Instructors can only manage assessments in their assigned cohorts.")
            if topic is not None and not Cohort.objects.filter(instructor_id=actor.pk).filter(
                Q(curriculum_id=topic.version.curriculum_id)
                | Q(curriculum_version__curriculum_id=topic.version.curriculum_id)
            ).exists():
                raise serializers.ValidationError("Instructors can only manage assessments in curricula assigned to their cohorts.")
        if self.instance and self.instance.status != Assessment.Status.DRAFT:
            raise serializers.ValidationError("Published assessments are immutable.")

        timing_mode = attrs.get("timing_mode", self.instance.timing_mode if self.instance else Assessment.TimingMode.WHOLE)
        duration = attrs.get("duration_seconds", self.instance.duration_seconds if self.instance else None)
        if timing_mode == Assessment.TimingMode.WHOLE and (duration is None or duration < 1):
            raise serializers.ValidationError({"duration_seconds": "Set a positive whole-assessment time limit."})
        attempt_limit = attrs.get("attempt_limit", self.instance.attempt_limit if self.instance else 1)
        if attempt_limit < 1:
            raise serializers.ValidationError({"attempt_limit": "Attempt limit must be at least one."})

        questions = attrs.get("questions")
        if questions is not None:
            question_ids = [item["question"].pk for item in questions]
            if len(question_ids) != len(set(question_ids)):
                raise serializers.ValidationError({"questions": "A question can only appear once in an assessment."})
            positions = [item.get("position", index) for index, item in enumerate(questions)]
            if len(positions) != len(set(positions)):
                raise serializers.ValidationError({"questions": "Question positions must be unique."})
            if cohort is not None and cohort.is_shared:
                legacy_branch_id = self.instance.branch_id if self.instance else None
                if any(item["question"].bank.cohort_id != cohort.pk and not (legacy_branch_id is not None and item["question"].bank.branch_id == legacy_branch_id) for item in questions):
                    raise serializers.ValidationError({"questions": "Questions must come from this shared cohort's question bank."})
            elif any(item["question"].bank.branch_id != branch.pk for item in questions):
                raise serializers.ValidationError({"questions": "Questions must come from this branch's question bank."})
            if timing_mode == Assessment.TimingMode.PER_QUESTION and any(not item.get("time_limit_seconds") for item in questions):
                raise serializers.ValidationError({"questions": "Set a time limit for every question in per-question mode."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        questions = validated_data.pop("questions", [])
        actor = self.context["request"].user
        cohort = validated_data.get("cohort")
        topic = validated_data.get("curriculum_topic")
        branch = (None if cohort.is_shared else cohort.branch) if cohort else topic.version.curriculum.branch
        assessment = Assessment.objects.create(branch=branch, created_by=actor, **validated_data)
        self._replace_questions(assessment, questions)
        return assessment

    @transaction.atomic
    def update(self, instance, validated_data):
        questions = validated_data.pop("questions", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        if questions is not None:
            self._replace_questions(instance, questions)
        return instance

    def _replace_questions(self, assessment, questions):
        AssessmentQuestion.objects.filter(assessment=assessment).delete()
        for position, item in enumerate(questions):
            AssessmentQuestion.objects.create(
                assessment=assessment,
                question=item["question"],
                points=item["points"],
                position=item.get("position", position),
                time_limit_seconds=item.get("time_limit_seconds"),
            )


class AssessmentStudentSerializer(serializers.ModelSerializer):
    question_count = serializers.SerializerMethodField()
    my_attempts = serializers.SerializerMethodField()
    attempt_details = serializers.SerializerMethodField()
    can_start = serializers.SerializerMethodField()

    class Meta:
        model = Assessment
        fields = (
            "id",
            "title",
            "description",
            "assessment_type",
            "timing_mode",
            "duration_seconds",
            "attempt_limit",
            "deadline_at",
            "question_count",
            "my_attempts",
            "attempt_details",
            "can_start",
            "results_released",
        )

    def get_question_count(self, obj):
        return AssessmentQuestion.objects.filter(assessment=obj).count()

    def get_my_attempts(self, obj):
        return AssessmentAttempt.objects.filter(assessment=obj, student=self.context["request"].user).count()

    def get_attempt_details(self, obj):
        attempts = AssessmentAttempt.objects.filter(assessment=obj, student=self.context["request"].user)
        return AssessmentAttemptSerializer(attempts, many=True, context=self.context).data

    def get_can_start(self, obj):
        return self.context["can_start"].get(obj.pk, False)


class AssessmentQuestionStudentSerializer(serializers.ModelSerializer):
    prompt = serializers.CharField(source="prompt_snapshot", read_only=True)
    options = serializers.SerializerMethodField()

    class Meta:
        model = AssessmentQuestion
        fields = ("id", "prompt", "question_type_snapshot", "options", "points", "position", "time_limit_seconds")

    def get_options(self, obj):
        return obj.options_snapshot


class AssessmentAttemptSerializer(serializers.ModelSerializer):
    assessment_title = serializers.CharField(source="assessment.title", read_only=True)
    question = serializers.SerializerMethodField()
    question_count = serializers.SerializerMethodField()
    answers = serializers.SerializerMethodField()
    score_percent = serializers.SerializerMethodField()
    results_released = serializers.BooleanField(source="assessment.results_released", read_only=True)

    class Meta:
        model = AssessmentAttempt
        fields = (
            "id",
            "assessment",
            "assessment_title",
            "attempt_number",
            "status",
            "started_at",
            "deadline_at",
            "current_question_position",
            "current_question_started_at",
            "current_question_deadline_at",
            "submitted_at",
            "score",
            "max_score",
            "score_percent",
            "question_count",
            "question",
            "answers",
            "results_released",
        )
        read_only_fields = fields

    def get_question_count(self, obj):
        return AssessmentQuestion.objects.filter(assessment=obj.assessment).count()

    def get_question(self, obj):
        current = AssessmentQuestion.objects.filter(
            assessment=obj.assessment,
            position=obj.current_question_position,
        ).first()
        if current is None or obj.status != AssessmentAttempt.Status.IN_PROGRESS:
            return None
        return AssessmentQuestionStudentSerializer(current).data

    def get_answers(self, obj):
        released = obj.assessment.results_released
        return [
            {
                "assessment_question": answer.assessment_question_id,
                "selected_option_ids": answer.selected_option_ids,
                "text_answer": answer.text_answer,
                "is_correct": answer.is_correct if released else None,
                "points_awarded": answer.points_awarded if released else None,
                "correct_option_ids": answer.assessment_question.correct_option_ids_snapshot if released else None,
                "explanation": answer.assessment_question.explanation_snapshot if released else None,
            }
            for answer in AssessmentAnswer.objects.filter(attempt=obj).select_related("assessment_question")
        ]

    def get_score_percent(self, obj):
        if not obj.assessment.results_released or obj.score is None or not obj.max_score:
            return None
        return round(float(obj.score / obj.max_score * 100), 1)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not instance.assessment.results_released:
            data["score"] = None
            data["max_score"] = None
        return data


class GraduationRequirementsSerializer(serializers.ModelSerializer):
    required_assessments = serializers.PrimaryKeyRelatedField(
        queryset=Assessment.objects.filter(status=Assessment.Status.PUBLISHED), many=True, allow_empty=False
    )

    class Meta:
        model = GraduationRequirements
        fields = ("minimum_attendance", "minimum_assessment_score", "required_assessments", "updated_at")
        read_only_fields = ("updated_at",)

    def validate_required_assessments(self, assessments):
        cohort = self.context["cohort"]
        if len({assessment.pk for assessment in assessments}) != len(assessments):
            raise serializers.ValidationError("An assessment can only be selected once.")
        for assessment in assessments:
            topic = assessment.curriculum_topic
            if assessment.cohort != cohort and not (
                topic is not None and cohort.curriculum_version_id == topic.version_id
            ):
                raise serializers.ValidationError("Select published assessments assigned to this cohort or its curriculum version.")
            if not cohort.is_shared and assessment.branch_id != cohort.branch_id:
                raise serializers.ValidationError("Assessments must belong to this cohort's branch.")
        return assessments


class CertificateUploadSerializer(serializers.Serializer):
    student = serializers.IntegerField(min_value=1)
    file = serializers.FileField()

    def validate_file(self, value):
        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("The PDF must be 10 MB or smaller.")
        if value.read(5) != b"%PDF-":
            raise serializers.ValidationError("Upload a valid PDF file.")
        value.seek(0)
        return value


class CertificateSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()
    verification_url = serializers.SerializerMethodField()
    has_uploaded_pdf = serializers.BooleanField(read_only=True)

    class Meta:
        model = Certificate
        fields = (
            "id",
            "certificate_number",
            "student",
            "student_name",
            "cohort",
            "cohort_name",
            "branch_name",
            "attendance_percentage",
            "assessment_average",
            "minimum_attendance",
            "minimum_assessment_score",
            "verification_code",
            "issued_at",
            "has_uploaded_pdf",
            "download_url",
            "verification_url",
        )
        read_only_fields = fields

    def _absolute_url(self, view_name, kwargs):
        path = reverse(view_name, kwargs=kwargs)
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    def get_download_url(self, obj):
        return self._absolute_url("certificate-download", {"certificate_id": obj.pk})

    def get_verification_url(self, obj):
        if obj.has_uploaded_pdf:
            return None
        return self._absolute_url("certificate-verify", {"verification_code": obj.verification_code})
