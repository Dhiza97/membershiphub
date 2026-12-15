from typing import cast
from typing import Any
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO

from django.http import FileResponse
from django.conf import settings
from django.db import transaction
from django.db.models import BooleanField, Case, Q, QuerySet, Value, When
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.permissions import IsSuperAdmin

from .models import (
    Attendance,
    Assessment,
    AssessmentAnswer,
    AssessmentAnswerOverride,
    AssessmentAttempt,
    AssessmentQuestion,
    Branch,
    Certificate,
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
    GraduationResultSnapshot,
    LearningMaterial,
    Notification,
    NotificationPreferences,
    PushSubscription,
    Question,
    QuestionBank,
    QuestionOption,
    Session,
    SessionAssignment,
)
from .certificates import render_certificate_pdf
from .grading import grade_written_answer, normalize_answer
from .notifications import deliver_push
from .serializers import (
    AttendanceCreateSerializer,
    AttendanceSerializer,
    AttendanceUpdateSerializer,
    AssessmentAttemptSerializer,
    AssessmentQuestionAdminSerializer,
    AssessmentQuestionStudentSerializer,
    AssessmentSerializer,
    RubricCriterionSerializer,
    ScoreOverrideSerializer,
    AssessmentStudentSerializer,
    BranchSerializer,
    ProgramSerializer,
    CertificateSerializer,
    CertificateUploadSerializer,
    CohortFilterSerializer,
    CohortSerializer,
    CurriculumAssignmentSerializer,
    CurriculumSerializer,
    CurriculumTopicSerializer,
    NotificationMessageSerializer,
    NotificationPreferencesSerializer,
    NotificationSerializer,
    PushSubscriptionSerializer,
    CurriculumVersionDetailSerializer,
    CurriculumVersionDraftSerializer,
    CurriculumVersionSummarySerializer,
    EnrollmentCreateSerializer,
    EnrollmentSerializer,
    GraduationRequirementsSerializer,
    QuestionBankQuestionSerializer,
    SessionSerializer,
    SessionAssignmentSerializer,
)


@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(_request):  # pyright: ignore[reportUnusedParameter]
    return Response({
        "status": "ok",
        "message": "MembershipHub API is running",
    })


class BranchListCreateView(ListCreateAPIView):
    serializer_class = BranchSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsSuperAdmin()]
        return [IsAuthenticated()]

    def get_queryset(self) -> QuerySet[Branch]:  # pyright: ignore[reportIncompatibleMethodOverride]
        user = self.request.user
        if isinstance(user, User) and user.is_super_admin():
            return cast(QuerySet[Branch], Branch.objects.all())
        branch_id = getattr(user, "branch_id", None)
        if isinstance(user, User) and user.is_branch_admin() and branch_id:
            return Branch.objects.filter(pk=branch_id)
        return Branch.objects.none()


class BranchDetailView(RetrieveUpdateAPIView):
    serializer_class = BranchSerializer

    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH"):
            return [IsAuthenticated(), IsSuperAdmin()]
        return [IsAuthenticated()]

    def get_queryset(self) -> QuerySet[Branch]:  # pyright: ignore[reportIncompatibleMethodOverride]
        user = self.request.user
        if isinstance(user, User) and user.is_super_admin():
            return cast(QuerySet[Branch], Branch.objects.all())
        branch_id = getattr(user, "branch_id", None)
        if isinstance(user, User) and user.is_branch_admin() and branch_id:
            return Branch.objects.filter(pk=branch_id)
        return Branch.objects.none()


class IsCohortManager(BasePermission):
    def has_permission(self, request, view) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.is_super_admin() or user.is_branch_admin())
        )


class IsSessionOperator(BasePermission):
    def has_permission(self, request, view) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (
                user.is_super_admin()
                or user.is_branch_admin()
                or user.application_role == User.ApplicationRole.INSTRUCTOR
            )
        )


class IsCurriculumStaff(BasePermission):
    def has_permission(self, request, view) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (
                user.is_super_admin()
                or user.is_branch_admin()
                or user.application_role == User.ApplicationRole.INSTRUCTOR
            )
        )


class ProgramScopeMixin:
    def get_program_queryset(self):
        user = self.request.user
        queryset = Program.objects.select_related("branch")
        if user.is_super_admin():
            return queryset
        if user.is_branch_admin() and user.branch_id:
            return queryset.filter(Q(branch__isnull=True) | Q(branch_id=user.branch_id))
        return queryset.none()


class ProgramListCreateView(ProgramScopeMixin, ListCreateAPIView):
    permission_classes = (IsAuthenticated, IsCohortManager)
    serializer_class = ProgramSerializer

    def get_queryset(self):
        return self.get_program_queryset()


class ProgramDetailView(ProgramScopeMixin, RetrieveUpdateAPIView):
    permission_classes = (IsAuthenticated, IsCohortManager)
    serializer_class = ProgramSerializer

    def get_queryset(self):
        return self.get_program_queryset()

    def get_object(self):
        program = super().get_object()
        if self.request.method in ("PUT", "PATCH") and self.request.user.is_branch_admin() and program.branch_id is None:
            raise PermissionDenied("Only Super Admins can edit global programs.")
        return program


class CohortScopeMixin:
    def get_cohort_queryset(self):
        request = cast(Request, getattr(self, "request"))
        user = request.user
        queryset = Cohort.objects.select_related("branch", "program", "instructor", "curriculum", "curriculum_version__curriculum").prefetch_related(
            "enrollments__student", "participating_branches"
        )
        if user.is_super_admin():
            return queryset
        if user.is_branch_admin() and user.branch_id:
            return queryset.filter(branch_id=user.branch_id, is_shared=False)
        if user.application_role == User.ApplicationRole.INSTRUCTOR:
            return queryset.filter(instructor_id=user.pk)
        return queryset.none()

    def get_cohort(self):
        kwargs = cast(dict[str, Any], getattr(self, "kwargs"))
        return get_object_or_404(
            self.get_cohort_queryset(),
            pk=kwargs["cohort_id"],
        )


class CohortListCreateView(CohortScopeMixin, ListCreateAPIView):
    serializer_class = CohortSerializer

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAuthenticated(), IsSessionOperator()]
        return [IsAuthenticated(), IsCohortManager()]

    def get_queryset(self) -> QuerySet[Cohort]:  # pyright: ignore[reportIncompatibleMethodOverride]
        queryset = self.get_cohort_queryset()
        request = cast(Request, self.request)
        filter_serializer = CohortFilterSerializer(data=request.query_params)
        filter_serializer.is_valid(raise_exception=True)
        params = cast(dict[str, Any], filter_serializer.validated_data)
        if "status" in params:
            queryset = queryset.filter(status=params["status"])
        if "branch" in params:
            queryset = queryset.filter(Q(branch=params["branch"]) | Q(is_shared=True, participating_branches=params["branch"])).distinct()
        if "instructor" in params:
            queryset = queryset.filter(instructor=params["instructor"])
        if params.get("search"):
            queryset = queryset.filter(name__icontains=params["search"])
        if "start_date_after" in params:
            queryset = queryset.filter(start_date__gte=params["start_date_after"])
        if "start_date_before" in params:
            queryset = queryset.filter(start_date__lte=params["start_date_before"])
        return queryset


class CohortDetailView(CohortScopeMixin, RetrieveUpdateAPIView):
    serializer_class = CohortSerializer

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAuthenticated(), IsSessionOperator()]
        return [IsAuthenticated(), IsCohortManager()]

    def get_queryset(self) -> QuerySet[Cohort]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return self.get_cohort_queryset()


class CohortEnrollmentListCreateView(CohortScopeMixin, ListCreateAPIView):
    permission_classes = (IsAuthenticated, IsCohortManager)

    def get_queryset(self) -> QuerySet[Enrollment]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return Enrollment.objects.filter(cohort=self.get_cohort()).select_related("student")

    def get_serializer_class(self) -> type[EnrollmentCreateSerializer] | type[EnrollmentSerializer]:  # pyright: ignore[reportIncompatibleMethodOverride]
        if self.request.method == "POST":
            return EnrollmentCreateSerializer
        return EnrollmentSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["cohort"] = self.get_cohort()
        return context


class CohortEnrollmentDeleteView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCohortManager)

    def delete(self, request, cohort_id, student_id):
        cohort = self.get_cohort()
        enrollment = get_object_or_404(
            Enrollment,
            cohort=cohort,
            student_id=student_id,
        )
        enrollment_count = Enrollment.objects.filter(cohort=cohort).count()
        if cohort.status == Cohort.Status.READY and enrollment_count <= 1:
            raise ValidationError({
                "students": "A Ready cohort must keep at least one enrolled Student."
            })
        enrollment.delete()
        return Response(status=204)


class CurriculumScopeMixin:
    def get_curriculum_queryset(self):
        request = cast(Request, getattr(self, "request"))
        user = request.user
        queryset = Curriculum.objects.select_related("branch").prefetch_related("versions")
        if user.is_super_admin():
            return queryset
        if user.is_branch_admin() and user.branch_id:
            return queryset.filter(branch_id=user.branch_id)
        if user.application_role == User.ApplicationRole.INSTRUCTOR:
            return queryset.filter(
                Q(cohorts__instructor_id=user.pk)
                | Q(versions__cohorts__instructor_id=user.pk)
            ).distinct()
        return queryset.none()

    def get_scoped_curriculum(self, curriculum_id):
        return get_object_or_404(self.get_curriculum_queryset(), pk=curriculum_id)


class CurriculumListCreateView(CurriculumScopeMixin, ListCreateAPIView):
    serializer_class = CurriculumSerializer

    def get_permissions(self):
        permission = IsCohortManager if self.request.method == "POST" else IsCurriculumStaff
        return [IsAuthenticated(), permission()]

    def get_queryset(self) -> QuerySet[Curriculum]:  # pyright: ignore[reportIncompatibleMethodOverride]
        queryset = self.get_curriculum_queryset()
        request = cast(Request, self.request)
        search = request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(name__icontains=search)
        if request.query_params.get("is_active") in ("true", "false"):
            queryset = queryset.filter(is_active=request.query_params["is_active"] == "true")
        return queryset

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["request"] = self.request
        return context


class StudentCurriculumListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if request.user.application_role != User.ApplicationRole.STUDENT:
            raise ValidationError({"detail": "Only Students can access curricula here."})
        cohorts = list(
            Cohort.objects.filter(enrollments__student=request.user)
            .select_related("curriculum", "curriculum_version__curriculum")
            .distinct()
        )
        cohort_ids = [cohort.pk for cohort in cohorts]
        curricula = Curriculum.objects.filter(is_active=True).filter(
            Q(cohorts__pk__in=cohort_ids)
            | Q(versions__cohorts__pk__in=cohort_ids)
        ).distinct().order_by("name")
        content = []
        for curriculum in curricula:
            assigned_cohorts = [
                cohort for cohort in cohorts
                if cohort.curriculum_id == curriculum.pk
                or (cohort.curriculum_version and cohort.curriculum_version.curriculum_id == curriculum.pk)
            ]
            version_ids = {
                cohort.curriculum_version_id
                for cohort in assigned_cohorts
                if cohort.curriculum_version_id
            }
            if not version_ids:
                latest = CurriculumVersion.objects.filter(
                    curriculum=curriculum,
                    status=CurriculumVersion.Status.PUBLISHED,
                ).order_by("-version_number").first()
                if latest:
                    version_ids.add(latest.pk)
            topics = CurriculumTopic.objects.filter(
                version_id__in=version_ids,
                version__status=CurriculumVersion.Status.PUBLISHED,
                is_active=True,
            ).prefetch_related("objectives", "lessons__materials")
            topic_content = []
            for topic in topics:
                topic_content.append({
                    "id": topic.pk,
                    "title": topic.title,
                    "description": topic.description,
                    "objectives": [
                        {"id": objective.pk, "text": objective.text}
                        for objective in topic.objectives.all()
                    ],
                    "lessons": [
                        {
                            "id": lesson.pk,
                            "title": lesson.title,
                            "description": lesson.description,
                            "materials": [
                                {
                                    "id": material.pk,
                                    "title": material.title,
                                    "url": material.url,
                                    "material_type": material.material_type,
                                    "description": material.description,
                                }
                                for material in lesson.materials.all()
                            ],
                        }
                        for lesson in topic.lessons.all()
                    ],
                })
            assignments = CurriculumAssignment.objects.filter(
                curriculum=curriculum,
                is_active=True,
            ).values("id", "title", "instructions", "due_date")
            content.append({
                "id": curriculum.pk,
                "title": curriculum.name,
                "cohorts": [{"id": cohort.pk, "name": cohort.name} for cohort in assigned_cohorts],
                "topics": topic_content,
                "assignments": list(assignments),
            })
        return Response(content)


class CurriculumDetailView(CurriculumScopeMixin, RetrieveUpdateAPIView):
    serializer_class = CurriculumSerializer

    permission_classes = (IsAuthenticated, IsCurriculumStaff)

    def get_queryset(self) -> QuerySet[Curriculum]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return self.get_curriculum_queryset()

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["request"] = self.request
        return context


class CurriculumTopicActivationView(CurriculumScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCurriculumStaff)

    def patch(self, request, curriculum_id, topic_id):
        curriculum = self.get_scoped_curriculum(curriculum_id)
        topic = get_object_or_404(
            CurriculumTopic.objects.select_related("version"),
            pk=topic_id,
            version__curriculum=curriculum,
        )
        is_active = request.data.get("is_active")
        if not isinstance(is_active, bool):
            raise ValidationError({"is_active": "Provide true or false."})
        if is_active and topic.version.status != CurriculumVersion.Status.PUBLISHED:
            raise ValidationError({"status": "Publish the curriculum version before activating a topic."})
        CurriculumTopic.objects.filter(pk=topic.pk).update(is_active=is_active)
        topic.refresh_from_db()
        return Response(CurriculumTopicSerializer(topic).data)


class CurriculumAssignmentListCreateView(CurriculumScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCurriculumStaff)

    def get(self, request, curriculum_id):
        curriculum = self.get_scoped_curriculum(curriculum_id)
        assignments = CurriculumAssignment.objects.filter(curriculum=curriculum)
        return Response(CurriculumAssignmentSerializer(assignments, many=True).data)

    def post(self, request, curriculum_id):
        curriculum = self.get_scoped_curriculum(curriculum_id)
        serializer = CurriculumAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assignment = serializer.save(curriculum=curriculum, created_by=request.user)
        return Response(CurriculumAssignmentSerializer(assignment).data, status=201)


class CurriculumAssignmentDetailView(CurriculumScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCurriculumStaff)

    def get_assignment(self, curriculum_id, assignment_id):
        curriculum = self.get_scoped_curriculum(curriculum_id)
        return get_object_or_404(CurriculumAssignment, curriculum=curriculum, pk=assignment_id)

    def patch(self, request, curriculum_id, assignment_id):
        assignment = self.get_assignment(curriculum_id, assignment_id)
        is_active = request.data.get("is_active")
        if "is_active" in request.data and not isinstance(is_active, bool):
            raise ValidationError({"is_active": "Provide true or false."})
        serializer = CurriculumAssignmentSerializer(assignment, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        assignment = serializer.save()
        if "is_active" in request.data:
            assignment.is_active = is_active
            assignment.save(update_fields=("is_active", "updated_at"))
        return Response(CurriculumAssignmentSerializer(assignment).data)


class CurriculumVersionListCreateView(CurriculumScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCurriculumStaff)

    def get(self, request, curriculum_id):
        curriculum = self.get_scoped_curriculum(curriculum_id)
        versions = CurriculumVersion.objects.filter(curriculum=curriculum)
        serializer = CurriculumVersionSummarySerializer(versions, many=True)
        return Response(serializer.data)

    @transaction.atomic
    def post(self, request, curriculum_id):
        curriculum = self.get_scoped_curriculum(curriculum_id)
        if CurriculumVersion.objects.filter(curriculum=curriculum, status=CurriculumVersion.Status.DRAFT).exists():
            raise ValidationError({"detail": "This curriculum already has an editable draft version."})

        previous = CurriculumVersion.objects.filter(curriculum=curriculum).exclude(
            status=CurriculumVersion.Status.DRAFT
        ).order_by("-version_number").first()
        version_number = (previous.version_number + 1) if previous else 1
        version = CurriculumVersion.objects.create(
            curriculum=curriculum,
            version_number=version_number,
            status=CurriculumVersion.Status.DRAFT,
            change_note=request.data.get("change_note", ""),
            created_by=request.user,
        )

        if previous is not None:
            for old_topic in CurriculumTopic.objects.filter(version=previous).prefetch_related(
                "objectives",
                "lessons__materials",
            ):
                topic = CurriculumTopic.objects.create(
                    version=version,
                    title=old_topic.title,
                    description=old_topic.description,
                    notes=old_topic.notes,
                    position=old_topic.position,
                )
                for objective in CurriculumObjective.objects.filter(topic=old_topic):
                    CurriculumObjective.objects.create(
                        topic=topic,
                        text=objective.text,
                        position=objective.position,
                    )
                for old_lesson in CurriculumLesson.objects.filter(topic=old_topic):
                    lesson = CurriculumLesson.objects.create(
                        topic=topic,
                        title=old_lesson.title,
                        description=old_lesson.description,
                        notes=old_lesson.notes,
                        position=old_lesson.position,
                    )
                    for material in LearningMaterial.objects.filter(lesson=old_lesson):
                        LearningMaterial.objects.create(
                            lesson=lesson,
                            title=material.title,
                            url=material.url,
                            material_type=material.material_type,
                            description=material.description,
                            position=material.position,
                        )

        return Response(CurriculumVersionDetailSerializer(version).data, status=201)


class CurriculumVersionDetailView(CurriculumScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCurriculumStaff)

    def get_version(self, curriculum_id, version_id):
        curriculum = self.get_scoped_curriculum(curriculum_id)
        return get_object_or_404(
            CurriculumVersion.objects.filter(curriculum=curriculum).prefetch_related(
                "topics__objectives",
                "topics__lessons__materials",
            ),
            pk=version_id,
        )

    def get(self, request, curriculum_id, version_id):
        version = self.get_version(curriculum_id, version_id)
        return Response(CurriculumVersionDetailSerializer(version).data)

    def patch(self, request, curriculum_id, version_id):
        version = self.get_version(curriculum_id, version_id)
        serializer = CurriculumVersionDraftSerializer(
            version,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        version.refresh_from_db()
        return Response(CurriculumVersionDetailSerializer(version).data)


class CurriculumVersionPublishView(CurriculumScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCurriculumStaff)

    def post(self, request, curriculum_id, version_id):
        version = get_object_or_404(
            CurriculumVersion.objects.filter(curriculum=self.get_scoped_curriculum(curriculum_id)),
            pk=version_id,
        )
        if version.status != CurriculumVersion.Status.DRAFT:
            raise ValidationError({"status": "Only a draft version can be published."})
        if not CurriculumTopic.objects.filter(version=version).exists():
            raise ValidationError({"topics": "Add at least one topic before publishing this curriculum."})
        version.status = CurriculumVersion.Status.PUBLISHED
        version.save()
        return Response(CurriculumVersionDetailSerializer(version).data)


class NotificationListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        notifications = Notification.objects.filter(recipient=request.user).select_related("cohort")
        return Response(NotificationSerializer(notifications, many=True).data)


class NotificationReadView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, notification_id):
        notification = get_object_or_404(Notification.objects.select_related("cohort"), pk=notification_id, recipient=request.user)
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=("read_at",))
        return Response(NotificationSerializer(notification).data)


class NotificationSettingsView(APIView):
    permission_classes = (IsAuthenticated,)

    def get_preferences(self, request):
        return NotificationPreferences.objects.get_or_create(user=request.user)[0]

    def get(self, request):
        preferences = self.get_preferences(request)
        return Response({
            **NotificationPreferencesSerializer(preferences).data,
            "push_configured": bool(settings.WEB_PUSH_PUBLIC_KEY and settings.WEB_PUSH_PRIVATE_KEY and settings.WEB_PUSH_SUBJECT),
            "vapid_public_key": settings.WEB_PUSH_PUBLIC_KEY,
        })

    def patch(self, request):
        preferences = self.get_preferences(request)
        serializer = NotificationPreferencesSerializer(preferences, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("push_enabled") and not PushSubscription.objects.filter(user=request.user).exists():
            raise ValidationError({"push_enabled": "Enable browser notifications on this device first."})
        serializer.save()
        return Response(serializer.data)


class PushSubscriptionView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        serializer = PushSubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not (settings.WEB_PUSH_PUBLIC_KEY and settings.WEB_PUSH_PRIVATE_KEY and settings.WEB_PUSH_SUBJECT):
            raise ValidationError({"detail": "Browser push is not configured on the server."})
        data = serializer.validated_data
        PushSubscription.objects.update_or_create(
            endpoint=data["endpoint"],
            defaults={"user": request.user, "p256dh": data["keys"]["p256dh"], "auth": data["keys"]["auth"]},
        )
        preferences, _ = NotificationPreferences.objects.get_or_create(user=request.user)
        preferences.push_enabled = True
        preferences.save(update_fields=("push_enabled",))
        return Response({"detail": "Browser notifications enabled."}, status=201)

    def delete(self, request):
        endpoint = request.data.get("endpoint")
        if not isinstance(endpoint, str):
            raise ValidationError({"endpoint": "Provide the subscription endpoint."})
        PushSubscription.objects.filter(user=request.user, endpoint=endpoint).delete()
        return Response(status=204)


class CohortNotificationCreateView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def post(self, request, cohort_id):
        cohort = self.get_cohort()
        serializer = NotificationMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recipients = list(Enrollment.objects.filter(cohort=cohort, student__is_active=True).exclude(student__notification_preferences__messages_enabled=False).values_list("student_id", flat=True))
        notifications = Notification.objects.bulk_create([
            Notification(recipient_id=recipient_id, cohort=cohort, **serializer.validated_data)
            for recipient_id in recipients
        ])
        for notification in notifications:
            transaction.on_commit(lambda notification_id=notification.pk: deliver_push(notification_id))
        return Response({"recipients": len(recipients)}, status=201)


class SessionScopeMixin(CohortScopeMixin):
    def get_session_queryset(self) -> QuerySet[Session]:
        return Session.objects.filter(cohort=self.get_cohort()).select_related("cohort__branch")

    def get_session(self):
        kwargs = cast(dict[str, Any], getattr(self, "kwargs"))
        return get_object_or_404(self.get_session_queryset(), pk=kwargs["session_id"])


class SessionListCreateView(CohortScopeMixin, ListCreateAPIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)
    serializer_class = SessionSerializer

    def get_queryset(self) -> QuerySet[Session]:  # pyright: ignore[reportIncompatibleMethodOverride]
        queryset = Session.objects.filter(cohort=self.get_cohort()).select_related("cohort__branch")
        request = cast(Request, self.request)
        status_filter = request.query_params.get("status")
        if status_filter in Session.Status.values:
            queryset = queryset.filter(status=status_filter)
        return queryset

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["cohort"] = self.get_cohort()
        return context


class SessionDetailView(SessionScopeMixin, RetrieveUpdateAPIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)
    serializer_class = SessionSerializer
    lookup_url_kwarg = "session_id"

    def get_queryset(self) -> QuerySet[Session]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return self.get_session_queryset()

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["cohort"] = self.get_cohort()
        return context


class SessionAssignmentListCreateView(SessionScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def post(self, request, cohort_id, session_id):
        session = self.get_session()
        serializer = SessionAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assignment = serializer.save(session=session, created_by=request.user)
        return Response(SessionAssignmentSerializer(assignment).data, status=201)


class SessionAssignmentDetailView(SessionScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def patch(self, request, cohort_id, session_id, assignment_id):
        assignment = get_object_or_404(SessionAssignment, session=self.get_session(), pk=assignment_id)
        serializer = SessionAssignmentSerializer(assignment, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class StudentSessionListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if request.user.application_role != User.ApplicationRole.STUDENT:
            raise PermissionDenied("Only students can access their sessions.")
        now = timezone.now()
        sessions = Session.objects.filter(
            cohort__enrollments__student=request.user,
            status=Session.Status.SCHEDULED,
            date__gte=now.date() - timedelta(days=1),
        ).select_related("cohort__branch").distinct()
        upcoming = []
        for session in sessions:
            branch_timezone = ZoneInfo(session.cohort.schedule_timezone)
            ends_at = datetime.combine(session.date, session.end_time, tzinfo=branch_timezone)
            if ends_at <= now:
                continue
            starts_at = datetime.combine(session.date, session.start_time, tzinfo=branch_timezone)
            upcoming.append((starts_at, {
                "id": session.pk,
                "title": session.title,
                "date": session.date,
                "start_time": session.start_time,
                "end_time": session.end_time,
                "timezone": session.cohort.schedule_timezone,
                "cohort_name": session.cohort.name,
            }))
        upcoming.sort(key=lambda item: (item[0], item[1]["id"]))
        return Response([item[1] for item in upcoming])


class StudentSessionAssignmentListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if request.user.application_role != User.ApplicationRole.STUDENT:
            raise PermissionDenied("Only students can access their assignments.")
        assignments = SessionAssignment.objects.filter(
            session__cohort__enrollments__student=request.user,
            session__status__in=(Session.Status.SCHEDULED, Session.Status.COMPLETED),
            is_active=True,
        ).select_related("session__cohort").distinct()
        return Response([{
            "id": assignment.pk,
            "title": assignment.title,
            "instructions": assignment.instructions,
            "due_date": assignment.due_date,
            "session_title": assignment.session.title,
            "cohort_name": assignment.session.cohort.name,
        } for assignment in assignments])


class SessionAttendanceListCreateView(SessionScopeMixin, ListCreateAPIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def get_queryset(self) -> QuerySet[Attendance]:  # pyright: ignore[reportIncompatibleMethodOverride]
        return Attendance.objects.filter(session=self.get_session()).select_related("student", "marked_by")

    def get_serializer_class(self) -> type[AttendanceCreateSerializer] | type[AttendanceSerializer]:  # pyright: ignore[reportIncompatibleMethodOverride]
        if self.request.method == "POST":
            return AttendanceCreateSerializer
        return AttendanceSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["session"] = self.get_session()
        return context


class SessionAttendanceDetailView(SessionScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def patch(self, request, cohort_id, session_id, student_id):
        session = self.get_session()
        attendance = get_object_or_404(
            Attendance.objects.select_related("session", "student"),
            session=session,
            student_id=student_id,
        )
        serializer = AttendanceUpdateSerializer(
            attendance,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save(marked_by=request.user)
        return Response(AttendanceSerializer(attendance).data)


class CohortAttendanceReportView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def get(self, request, cohort_id):
        cohort = self.get_cohort()
        branch_timezone = ZoneInfo(cohort.schedule_timezone)
        enrollments = list(
            Enrollment.objects.filter(cohort=cohort)
            .select_related("student")
            .order_by("student__last_name", "student__first_name", "pk")
        )
        sessions = list(
            Session.objects.filter(cohort=cohort)
            .prefetch_related("attendance_records")
            .order_by("date", "start_time", "pk")
        )
        completed_sessions = [session for session in sessions if session.status == Session.Status.COMPLETED]
        student_rows = []
        overall_attended = 0
        overall_denominator = 0

        for enrollment in enrollments:
            enrolled_on = timezone.localtime(enrollment.created_at, branch_timezone).date()
            eligible = [session for session in completed_sessions if session.date >= enrolled_on]
            records = {
                getattr(record, "session_id", None): record
                for record in Attendance.objects.filter(
                    session__in=eligible,
                    student_id=getattr(enrollment, "student_id", None),
                )
            }
            excused = sum(record.status == Attendance.Status.EXCUSED for record in records.values())
            attended = sum(
                record.status in (Attendance.Status.PRESENT, Attendance.Status.LATE)
                for record in records.values()
            )
            denominator = max(0, len(eligible) - excused)
            percentage = round(attended * 100 / denominator, 1) if denominator else None
            overall_attended += attended
            overall_denominator += denominator
            student_rows.append({
                "student": {
                    "id": getattr(enrollment, "student_id", None),
                    "username": enrollment.student.username,
                    "first_name": enrollment.student.first_name,
                    "last_name": enrollment.student.last_name,
                },
                "completed_sessions": len(eligible),
                "excused_sessions": excused,
                "attended_sessions": attended,
                "attendance_percentage": percentage,
            })

        session_rows = []
        for session in sessions:
            local_enrollments = [
                enrollment
                for enrollment in enrollments
                if timezone.localtime(enrollment.created_at, branch_timezone).date() <= session.date
            ]
            status_counts = {
                status: Attendance.objects.filter(session=session, status=status).count()
                for status in Attendance.Status.values
            }
            recorded_count = sum(status_counts.values())
            session_rows.append({
                "id": session.pk,
                "title": session.title,
                "date": session.date,
                "start_time": session.start_time,
                "end_time": session.end_time,
                "status": session.status,
                "eligible_students": len(local_enrollments),
                "present": status_counts[Attendance.Status.PRESENT],
                "late": status_counts[Attendance.Status.LATE],
                "absent": status_counts[Attendance.Status.ABSENT],
                "excused": status_counts[Attendance.Status.EXCUSED],
                "unrecorded": max(0, len(local_enrollments) - recorded_count),
            })

        return Response({
            "cohort": {"id": cohort.pk, "name": cohort.name},
            "timezone": cohort.schedule_timezone,
            "session_count": len(sessions),
            "completed_session_count": len(completed_sessions),
            "scheduled_session_count": sum(session.status == Session.Status.SCHEDULED for session in sessions),
            "cancelled_session_count": sum(session.status == Session.Status.CANCELLED for session in sessions),
            "attendance_percentage": round(overall_attended * 100 / overall_denominator, 1) if overall_denominator else None,
            "students": student_rows,
            "sessions": session_rows,
        })


class IsAssessmentAuthor(BasePermission):
    def has_permission(self, request, view) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (
                user.is_super_admin()
                or user.is_branch_admin()
                or user.application_role == User.ApplicationRole.INSTRUCTOR
            )
        )


class AssessmentScopeMixin:
    def get_assessment_queryset(self):
        request = cast(Request, getattr(self, "request"))
        user = request.user
        queryset = Assessment.objects.select_related(
            "branch", "cohort", "cohort__instructor", "curriculum_topic__version__curriculum"
        ).prefetch_related("assessment_questions__question")
        if user.is_super_admin():
            return queryset
        if user.is_branch_admin() and user.branch_id:
            return queryset.filter(branch_id=user.branch_id).exclude(cohort__is_shared=True)
        if user.application_role == User.ApplicationRole.INSTRUCTOR and user.branch_id:
            return queryset.filter(
                Q(cohort__is_shared=True, cohort__instructor_id=user.pk)
                | (Q(branch_id=user.branch_id) & (
                    Q(cohort__instructor_id=user.pk)
                    | Q(curriculum_topic__version__curriculum__cohorts__instructor_id=user.pk)
                    | Q(curriculum_topic__version__cohorts__instructor_id=user.pk)
                ))
            ).distinct()
        return queryset.none()

    def get_assessment(self, assessment_id):
        return get_object_or_404(self.get_assessment_queryset(), pk=assessment_id)


class QuestionBankQuestionListCreateView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    def get_bank(self, request):
        user = request.user
        cohort_id = request.query_params.get("cohort")
        if cohort_id:
            cohort = get_object_or_404(self.get_cohort_queryset(), pk=cohort_id, is_shared=True)
            bank, _ = QuestionBank.objects.get_or_create(cohort=cohort)
            return bank
        branch_id = user.branch_id
        if user.is_super_admin():
            branch_id = request.query_params.get("branch")
        if not branch_id:
            raise ValidationError({"branch": "A branch is required to access a question bank."})
        branch = get_object_or_404(Branch, pk=branch_id)
        if not user.is_super_admin() and branch.pk != user.branch_id:
            raise ValidationError({"branch": "You can only manage your own branch's question bank."})
        bank, _ = QuestionBank.objects.get_or_create(branch=branch)
        return bank

    def get(self, request):
        bank = self.get_bank(request)
        questions = Question.objects.filter(bank=bank).prefetch_related("options")
        serializer = QuestionBankQuestionSerializer(questions, many=True)
        return Response(serializer.data)

    def post(self, request):
        bank = self.get_bank(request)
        serializer = QuestionBankQuestionSerializer(
            data=request.data,
            context={"request": request, "bank": bank},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=201)


class QuestionBankQuestionDetailView(APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    def get_question(self, request, question_id):
        user = request.user
        queryset = Question.objects.select_related("bank__branch").prefetch_related("options")
        if user.application_role == User.ApplicationRole.INSTRUCTOR:
            queryset = queryset.filter(Q(bank__branch_id=user.branch_id) | Q(bank__cohort__instructor_id=user.pk))
        elif not user.is_super_admin():
            queryset = queryset.filter(bank__branch_id=user.branch_id)
        return get_object_or_404(queryset, pk=question_id)

    def get(self, request, question_id):
        return Response(QuestionBankQuestionSerializer(self.get_question(request, question_id)).data)

    def patch(self, request, question_id):
        question = self.get_question(request, question_id)
        serializer = QuestionBankQuestionSerializer(question, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class AssessmentListCreateView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    def get(self, request):
        assessments = self.get_assessment_queryset()
        return Response(AssessmentSerializer(assessments, many=True, context={"request": request}).data)

    def post(self, request):
        serializer = AssessmentSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        assessment = serializer.save()
        return Response(AssessmentSerializer(assessment, context={"request": request}).data, status=201)


class AssessmentDetailView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    def get(self, request, assessment_id):
        assessment = self.get_assessment(assessment_id)
        return Response(AssessmentSerializer(assessment, context={"request": request}).data)

    def patch(self, request, assessment_id):
        assessment = self.get_assessment(assessment_id)
        serializer = AssessmentSerializer(
            assessment,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(AssessmentSerializer(assessment, context={"request": request}).data)


class AssessmentPublishView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    @transaction.atomic
    def post(self, request, assessment_id):
        assessment = self.get_assessment(assessment_id)
        if assessment.status != Assessment.Status.DRAFT:
            raise ValidationError({"status": "Only a draft assessment can be published."})
        if assessment.assessment_type == Assessment.Type.THEORY:
            raise ValidationError({"assessment_type": "Choose Quiz or Examination before publishing."})
        items = list(
            AssessmentQuestion.objects.select_related("question")
            .filter(assessment=assessment)
            .order_by("position", "pk")
        )
        if not items:
            raise ValidationError({"questions": "Add at least one question before publishing."})
        if assessment.timing_mode == Assessment.TimingMode.PER_QUESTION and any(not item.time_limit_seconds for item in items):
            raise ValidationError({"questions": "Every question needs a positive time limit."})
        for item in items:
            options = list(QuestionOption.objects.filter(question=item.question).order_by("position", "pk"))
            if item.question.question_type == Question.Type.WRITTEN:
                rubric = RubricCriterionSerializer(data=item.question.rubric, many=True)
                if not rubric.is_valid() or not 1 <= len(item.question.rubric) <= 40:
                    raise ValidationError({"questions": f"Question {item.question_id} needs a valid weighted rubric."})
                phrases = [normalize_answer(criterion["phrase"]) for criterion in rubric.validated_data]
                if len(set(phrases)) != len(phrases):
                    raise ValidationError({"questions": f"Question {item.question_id} has duplicate rubric phrases."})
                item.rubric_snapshot = [{"phrase": criterion["phrase"], "weight": str(criterion["weight"])} for criterion in rubric.validated_data]
            else:
                if len(options) < 2 or not any(option.is_correct for option in options):
                    raise ValidationError({"questions": f"Question {getattr(item, 'question_id', None)} needs at least two options and a correct answer."})
                if item.question.question_type == Question.Type.SINGLE and sum(option.is_correct for option in options) != 1:
                    raise ValidationError({"questions": f"Question {getattr(item, 'question_id', None)} must have exactly one correct option."})
                item.rubric_snapshot = []
            item.prompt_snapshot = item.question.prompt
            item.question_type_snapshot = item.question.question_type
            item.options_snapshot = [{"id": option.pk, "text": option.text} for option in options]
            item.correct_option_ids_snapshot = [option.pk for option in options if option.is_correct]
            item.explanation_snapshot = item.question.explanation
            item.save()
        assessment.status = Assessment.Status.PUBLISHED
        assessment.save()
        return Response(AssessmentSerializer(assessment, context={"request": request}).data)


class AssessmentUnpublishView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    @transaction.atomic
    def post(self, request, assessment_id):
        scoped_assessment = self.get_assessment(assessment_id)
        assessment = get_object_or_404(Assessment.objects.select_for_update(), pk=scoped_assessment.pk)
        if assessment.status != Assessment.Status.PUBLISHED:
            raise ValidationError({"status": "Only a published assessment can be unpublished."})
        if AssessmentAttempt.objects.filter(assessment=assessment).exists():
            raise ValidationError({"status": "An assessment cannot be unpublished after a student has started an attempt."})
        assessment.status = Assessment.Status.DRAFT
        assessment.save()
        return Response(AssessmentSerializer(assessment, context={"request": request}).data)


class AssessmentNewVersionView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    @transaction.atomic
    def post(self, request, assessment_id):
        original = self.get_assessment(assessment_id)
        if original.status != Assessment.Status.PUBLISHED:
            raise ValidationError({"status": "Only a published assessment can be copied to a new draft."})
        assessment_type = original.assessment_type
        if assessment_type == Assessment.Type.THEORY:
            assessment_type = request.data.get("assessment_type")
            if assessment_type not in (Assessment.Type.QUIZ, Assessment.Type.EXAM):
                raise ValidationError({"assessment_type": "Choose Quiz or Examination for the new version."})
        draft = Assessment.objects.create(
            branch=original.branch,
            cohort=original.cohort,
            session=original.session,
            curriculum_topic=original.curriculum_topic,
            title=original.title,
            description=original.description,
            assessment_type=assessment_type,
            timing_mode=original.timing_mode,
            duration_seconds=original.duration_seconds,
            attempt_limit=original.attempt_limit,
            deadline_at=original.deadline_at,
            created_by=request.user,
        )
        for item in AssessmentQuestion.objects.filter(assessment=original):
            AssessmentQuestion.objects.create(
                assessment=draft, question=item.question, position=item.position,
                points=item.points, time_limit_seconds=item.time_limit_seconds,
            )
        return Response(AssessmentSerializer(draft, context={"request": request}).data, status=201)


class AssessmentAttemptListView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    def get(self, request, assessment_id):
        assessment = self.get_assessment(assessment_id)
        attempts = AssessmentAttempt.objects.filter(assessment=assessment).select_related("student").order_by(
            "student__last_name", "student__first_name", "attempt_number"
        )
        return Response([
            {
                **dict(AssessmentAttemptSerializer(attempt, context={"request": request}).data),
                "score": attempt.score,
                "max_score": attempt.max_score,
                "student": {
                    "id": getattr(attempt, "student_id", None),
                    "name": attempt.student.get_full_name() or attempt.student.username,
                    "username": attempt.student.username,
                },
                "answers": [
                    {
                        "id": answer.pk,
                        "assessment_question": getattr(answer, "assessment_question_id", None),
                        "prompt": answer.assessment_question.prompt_snapshot,
                        "question_type": answer.assessment_question.question_type_snapshot,
                        "text_answer": answer.text_answer,
                        "selected_option_ids": answer.selected_option_ids,
                        "is_correct": answer.is_correct,
                        "points_awarded": answer.points_awarded,
                        "maximum_points": answer.assessment_question.points,
                        "automatic_points": answer.automatic_points,
                        "rubric_results": answer.rubric_results,
                        "overrides": [{"previous_points": entry.previous_points, "new_points": entry.new_points, "reason": entry.reason, "changed_by": entry.changed_by.get_full_name() or entry.changed_by.username, "created_at": entry.created_at} for entry in answer.overrides.all()],
                        "correct_option_ids": answer.assessment_question.correct_option_ids_snapshot,
                        "explanation": answer.assessment_question.explanation_snapshot,
                    }
                    for answer in AssessmentAnswer.objects.filter(attempt=attempt).select_related("assessment_question").prefetch_related("overrides__changed_by")
                ],
            }
            for attempt in attempts
        ])


class AssessmentAnswerOverrideView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    @transaction.atomic
    def post(self, request, assessment_id, attempt_id, answer_id):
        scoped_assessment = self.get_assessment(assessment_id)
        assessment = Assessment.objects.select_for_update().get(pk=scoped_assessment.pk)
        attempt = get_object_or_404(AssessmentAttempt.objects.select_for_update(), pk=attempt_id, assessment=assessment)
        answer = get_object_or_404(AssessmentAnswer.objects.select_for_update().select_related("assessment_question"), pk=answer_id, attempt=attempt)
        if attempt.status == AssessmentAttempt.Status.IN_PROGRESS or attempt.score is None:
            raise ValidationError({"attempt": "Only submitted or timed-out attempts can be reviewed."})
        if answer.assessment_question.question_type_snapshot != Question.Type.WRITTEN:
            raise ValidationError({"answer": "Only written answers can be overridden."})
        serializer = ScoreOverrideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_points = serializer.validated_data["new_points"]
        if new_points > answer.assessment_question.points:
            raise ValidationError({"new_points": "The score cannot exceed the question's maximum points."})
        previous_points = answer.points_awarded
        AssessmentAnswerOverride.objects.create(
            answer=answer, previous_points=previous_points, new_points=new_points,
            reason=serializer.validated_data["reason"], changed_by=request.user,
        )
        answer.points_awarded = new_points
        answer.is_correct = new_points == answer.assessment_question.points
        answer.save(update_fields=("points_awarded", "is_correct"))
        attempt.score = attempt.score - previous_points + new_points
        attempt.save(update_fields=("score",))
        return Response({"answer_id": answer.pk, "points_awarded": answer.points_awarded, "attempt_score": attempt.score})


class AssessmentResultsReleaseView(AssessmentScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsAssessmentAuthor)

    @transaction.atomic
    def post(self, request, assessment_id):
        assessment = self.get_assessment(assessment_id)
        assessment = Assessment.objects.select_for_update().get(pk=assessment.pk)
        if assessment.status != Assessment.Status.PUBLISHED:
            raise ValidationError({"status": "Publish the assessment before releasing results."})
        attempts = AssessmentAttempt.objects.filter(assessment=assessment)
        for attempt in attempts.select_for_update().select_related("assessment"):
            _advance_expired_attempt(attempt)
        if not attempts.exclude(status=AssessmentAttempt.Status.IN_PROGRESS).exists():
            raise ValidationError({"attempts": "There are no submitted attempts to release."})
        if attempts.filter(status=AssessmentAttempt.Status.IN_PROGRESS).exists():
            raise ValidationError({"attempts": "All attempts must be submitted before releasing results."})
        assessment.results_released = True
        assessment.save(update_fields=("results_released", "updated_at"))
        return Response({"assessment_id": assessment.pk, "results_released": True})


class StudentAssessmentListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if request.user.application_role != User.ApplicationRole.STUDENT:
            raise ValidationError({"detail": "Only Students can access assessments here."})
        cohort_ids = list(Enrollment.objects.filter(student=request.user).values_list("cohort_id", flat=True))
        assessments = Assessment.objects.filter(status=Assessment.Status.PUBLISHED, cohort_id__in=cohort_ids)
        now = timezone.now()
        can_start = {}
        for assessment in assessments:
            attempts = AssessmentAttempt.objects.filter(assessment=assessment, student=request.user)
            with transaction.atomic():
                for attempt in attempts.select_for_update().select_related("assessment"):
                    _advance_expired_attempt(attempt)
            can_start[assessment.pk] = (
                (assessment.deadline_at is None or now < assessment.deadline_at)
                and not assessment.results_released
                and not attempts.filter(status=AssessmentAttempt.Status.IN_PROGRESS).exists()
                and attempts.count() < assessment.attempt_limit
            )
        return Response(AssessmentStudentSerializer(
            assessments,
            many=True,
            context={"request": request, "can_start": can_start},
        ).data)


def _grade_attempt(attempt, status):
    questions = list(AssessmentQuestion.objects.filter(assessment=attempt.assessment).order_by("position", "pk"))
    score = Decimal("0.00")
    max_score = Decimal("0.00")
    for question in questions:
        correct_ids = {int(option_id) for option_id in question.correct_option_ids_snapshot}
        answer, _ = AssessmentAnswer.objects.get_or_create(
            attempt=attempt,
            assessment_question=question,
            defaults={"selected_option_ids": []},
        )
        if question.question_type_snapshot == Question.Type.WRITTEN:
            answer.points_awarded, answer.rubric_results = grade_written_answer(answer.text_answer, question.rubric_snapshot, question.points)
            answer.automatic_points = answer.points_awarded
            answer.is_correct = answer.points_awarded == question.points
        else:
            selected_ids = {int(option_id) for option_id in answer.selected_option_ids}
            answer.is_correct = selected_ids == correct_ids
            answer.points_awarded = question.points if answer.is_correct else Decimal("0.00")
        answer.save(update_fields=("is_correct", "points_awarded", "automatic_points", "rubric_results"))
        max_score += question.points
        score += answer.points_awarded
    attempt.score = score
    attempt.max_score = max_score
    attempt.status = status
    attempt.submitted_at = timezone.now()
    attempt.save(update_fields=("score", "max_score", "status", "submitted_at"))


def _question_deadline(assessment_question, started_at, assessment_deadline):
    question_deadline = started_at + timedelta(seconds=assessment_question.time_limit_seconds)
    if assessment_deadline is not None:
        return min(question_deadline, assessment_deadline)
    return question_deadline


def _advance_expired_attempt(attempt):
    if attempt.status != AssessmentAttempt.Status.IN_PROGRESS:
        return
    now = timezone.now()
    if attempt.deadline_at and now >= attempt.deadline_at:
        _grade_attempt(attempt, AssessmentAttempt.Status.TIMED_OUT)
        return
    if attempt.assessment.timing_mode != Assessment.TimingMode.PER_QUESTION:
        return
    while attempt.current_question_deadline_at and now >= attempt.current_question_deadline_at:
        next_question = AssessmentQuestion.objects.filter(
            assessment=attempt.assessment,
            position__gt=attempt.current_question_position,
        ).order_by("position", "pk").first()
        if next_question is None:
            _grade_attempt(attempt, AssessmentAttempt.Status.TIMED_OUT)
            return
        started_at = attempt.current_question_deadline_at
        attempt.current_question_position = next_question.position
        attempt.current_question_started_at = started_at
        attempt.current_question_deadline_at = _question_deadline(next_question, started_at, attempt.deadline_at)
        attempt.save(update_fields=(
            "current_question_position", "current_question_started_at", "current_question_deadline_at"
        ))


class StudentAssessmentAttemptStartView(APIView):
    permission_classes = (IsAuthenticated,)

    @transaction.atomic
    def post(self, request, assessment_id):
        student = request.user
        if student.application_role != User.ApplicationRole.STUDENT:
            raise ValidationError({"detail": "Only Students can start assessment attempts."})
        assessment = get_object_or_404(Assessment.objects.select_for_update(), pk=assessment_id, status=Assessment.Status.PUBLISHED)
        enrolled = (
            getattr(assessment, "cohort_id", None) is not None
            and Enrollment.objects.filter(cohort_id=getattr(assessment, "cohort_id", None), student=student).exists()
        )
        if not enrolled:
            raise ValidationError({"assessment": "You are not enrolled in this assessment's cohort."})
        now = timezone.now()
        if assessment.results_released:
            raise ValidationError({"assessment": "Results have been released; new attempts are closed."})
        if assessment.deadline_at and now >= assessment.deadline_at:
            raise ValidationError({"deadline_at": "The assessment deadline has passed."})
        attempts = AssessmentAttempt.objects.select_for_update().filter(assessment=assessment, student=student)
        for attempt in attempts.select_related("assessment"):
            _advance_expired_attempt(attempt)
        if attempts.filter(status=AssessmentAttempt.Status.IN_PROGRESS).exists():
            raise ValidationError({"attempt": "An attempt is already in progress."})
        attempt_number = attempts.count() + 1
        if attempt_number > assessment.attempt_limit:
            raise ValidationError({"attempt_limit": "You have reached the attempt limit."})
        first_question = AssessmentQuestion.objects.filter(assessment=assessment).order_by("position", "pk").first()
        if first_question is None:
            raise ValidationError({"questions": "This assessment has no questions."})
        whole_deadline = (
            now + timedelta(seconds=assessment.duration_seconds)
            if assessment.timing_mode == Assessment.TimingMode.WHOLE and assessment.duration_seconds
            else None
        )
        if assessment.deadline_at:
            whole_deadline = min(whole_deadline, assessment.deadline_at) if whole_deadline else assessment.deadline_at
        question_deadline = None
        if assessment.timing_mode == Assessment.TimingMode.PER_QUESTION:
            question_deadline = _question_deadline(first_question, now, whole_deadline)
        attempt = AssessmentAttempt.objects.create(
            assessment=assessment,
            student=student,
            attempt_number=attempt_number,
            started_at=now,
            deadline_at=whole_deadline,
            current_question_position=first_question.position,
            current_question_started_at=now,
            current_question_deadline_at=question_deadline,
        )
        return Response(AssessmentAttemptSerializer(attempt, context={"request": request}).data, status=201)


class StudentAssessmentAttemptDetailView(APIView):
    permission_classes = (IsAuthenticated,)

    def get_attempt(self, request, attempt_id):
        return get_object_or_404(
            AssessmentAttempt.objects.select_related("assessment"),
            pk=attempt_id,
            student=request.user,
            student__application_role=User.ApplicationRole.STUDENT,
        )

    def get(self, request, attempt_id):
        with transaction.atomic():
            attempt = AssessmentAttempt.objects.select_for_update().select_related("assessment").get(pk=self.get_attempt(request, attempt_id).pk)
            _advance_expired_attempt(attempt)
            attempt.refresh_from_db()
        return Response(AssessmentAttemptSerializer(attempt, context={"request": request}).data)

    @transaction.atomic
    def post(self, request, attempt_id):
        scoped_attempt = self.get_attempt(request, attempt_id)
        if (
            request.user.application_role != User.ApplicationRole.STUDENT
            or getattr(scoped_attempt, "student_id", None) != request.user.pk
        ):
            raise ValidationError({"attempt": "Only the Student who owns this attempt can submit answers."})
        attempt = AssessmentAttempt.objects.select_for_update().select_related("assessment").get(pk=scoped_attempt.pk)
        previous_position = attempt.current_question_position
        _advance_expired_attempt(attempt)
        attempt.refresh_from_db()
        if attempt.status != AssessmentAttempt.Status.IN_PROGRESS or attempt.current_question_position != previous_position:
            return Response(AssessmentAttemptSerializer(attempt, context={"request": request}).data)
        question = AssessmentQuestion.objects.filter(
            assessment=attempt.assessment,
            position=attempt.current_question_position,
        ).first()
        if question is None:
            _grade_attempt(attempt, AssessmentAttempt.Status.SUBMITTED)
            return Response(AssessmentAttemptSerializer(attempt, context={"request": request}).data)
        selected_option_ids = request.data.get("selected_option_ids", [])
        if not isinstance(selected_option_ids, list) or any(not isinstance(value, int) for value in selected_option_ids):
            raise ValidationError({"selected_option_ids": "Provide a list of option IDs."})
        if len(selected_option_ids) != len(set(selected_option_ids)):
            raise ValidationError({"selected_option_ids": "An option cannot be selected more than once."})
        valid_option_ids = {item["id"] for item in question.options_snapshot}
        if not set(selected_option_ids).issubset(valid_option_ids):
            raise ValidationError({"selected_option_ids": "Choose only options belonging to the current question."})
        if question.question_type_snapshot == Question.Type.SINGLE and len(selected_option_ids) > 1:
            raise ValidationError({"selected_option_ids": "Select at most one option for this question."})
        text_answer = request.data.get("text_answer", "")
        if not isinstance(text_answer, str) or len(text_answer) > 10000:
            raise ValidationError({"text_answer": "Provide text of at most 10,000 characters."})
        if question.question_type_snapshot == Question.Type.WRITTEN and selected_option_ids:
            raise ValidationError({"selected_option_ids": "Written questions do not accept selected options."})
        if question.question_type_snapshot != Question.Type.WRITTEN and text_answer:
            raise ValidationError({"text_answer": "This question accepts selected options only."})
        if "assessment_question" in request.data and request.data["assessment_question"] != question.pk:
            raise ValidationError({"assessment_question": "This is not the current question."})
        action = request.data.get("action", "next")
        if action not in ("save", "next", "submit"):
            raise ValidationError({"action": "Choose save, next, or submit."})
        AssessmentAnswer.objects.update_or_create(
            attempt=attempt,
            assessment_question=question,
            defaults={"selected_option_ids": selected_option_ids, "text_answer": text_answer},
        )
        next_question = AssessmentQuestion.objects.filter(
            assessment=attempt.assessment,
            position__gt=attempt.current_question_position,
        ).order_by("position", "pk").first()
        if action == "submit" or (action == "next" and next_question is None):
            _grade_attempt(attempt, AssessmentAttempt.Status.SUBMITTED)
        elif action == "next" and next_question is not None:
            now = timezone.now()
            attempt.current_question_position = next_question.position
            attempt.current_question_started_at = now
            attempt.current_question_deadline_at = (
                _question_deadline(next_question, now, attempt.deadline_at)
                if attempt.assessment.timing_mode == Assessment.TimingMode.PER_QUESTION
                else None
            )
            attempt.save(update_fields=(
                "current_question_position", "current_question_started_at", "current_question_deadline_at"
            ))
        attempt.refresh_from_db()
        return Response(AssessmentAttemptSerializer(attempt, context={"request": request}).data)


def build_graduation_report(cohort, requirements):
    assessments = list(requirements.required_assessments.select_related("curriculum_topic").order_by("pk"))
    sessions = list(Session.objects.filter(cohort=cohort, status=Session.Status.COMPLETED))
    enrollments = list(Enrollment.objects.filter(cohort=cohort).select_related("student").order_by(
        "student__last_name", "student__first_name", "pk"
    ))
    student_ids = [enrollment.student.pk for enrollment in enrollments]
    attendance_by_student = {}
    for record in Attendance.objects.filter(session__in=sessions, student_id__in=student_ids):
        attendance_by_student.setdefault(getattr(record, "student_id"), []).append(record)
    attempts_by_student_assessment = {}
    for attempt in AssessmentAttempt.objects.filter(
        assessment__in=assessments, student_id__in=student_ids,
        status__in=(AssessmentAttempt.Status.SUBMITTED, AssessmentAttempt.Status.TIMED_OUT),
        score__isnull=False, max_score__gt=0,
    ).order_by("-attempt_number", "-pk"):
        key = (getattr(attempt, "student_id"), getattr(attempt, "assessment_id"))
        attempts_by_student_assessment.setdefault(key, attempt)
    branch_timezone = ZoneInfo(cohort.schedule_timezone)
    rows = []
    for enrollment in enrollments:
        enrolled_on = timezone.localtime(enrollment.created_at, branch_timezone).date()
        eligible_sessions = [session for session in sessions if session.date >= enrolled_on]
        eligible_ids = {session.pk for session in eligible_sessions}
        records = [record for record in attendance_by_student.get(enrollment.student.pk, []) if getattr(record, "session_id") in eligible_ids]
        attended = sum(record.status in (Attendance.Status.PRESENT, Attendance.Status.LATE) for record in records)
        excused = sum(record.status == Attendance.Status.EXCUSED for record in records)
        denominator = len(eligible_sessions) - excused
        attendance = Decimal(attended) * 100 / Decimal(denominator) if denominator else None
        assessment_rows = []
        scores = []
        for assessment in assessments:
            topic = assessment.curriculum_topic
            applicable = getattr(assessment, "cohort_id") == cohort.pk or (
                topic is not None and getattr(topic, "version_id") == getattr(cohort, "curriculum_version_id")
            )
            attempt = attempts_by_student_assessment.get((enrollment.student.pk, assessment.pk)) if applicable else None
            percentage = (
                attempt.score * 100 / attempt.max_score
                if attempt and attempt.score is not None and attempt.max_score
                else None
            )
            if percentage is not None:
                scores.append(percentage)
            assessment_rows.append({
                "id": assessment.pk,
                "title": assessment.title,
                "attempt_number": attempt.attempt_number if attempt else None,
                "score_percentage": round(float(percentage), 2) if percentage is not None else None,
            })
        average = sum(scores, Decimal("0")) / len(scores) if scores else None
        reasons = []
        incomplete = attendance is None or len(scores) != len(assessments) or not assessments
        if attendance is None:
            reasons.append("Attendance is not available.")
        elif attendance < requirements.minimum_attendance:
            reasons.append("Attendance is below the required minimum.")
        if not assessments:
            reasons.append("No required assessments have been selected.")
        elif len(scores) != len(assessments):
            reasons.append("Required assessments are incomplete.")
        if average is not None and average < requirements.minimum_assessment_score:
            reasons.append("Assessment average is below the required minimum.")
        eligibility = "INCOMPLETE" if incomplete else "INELIGIBLE" if reasons else "ELIGIBLE"
        student = enrollment.student
        rows.append({
            "student": {"id": student.pk, "username": student.username, "first_name": student.first_name, "last_name": student.last_name},
            "attendance_percentage": round(float(attendance), 2) if attendance is not None else None,
            "completed_sessions": len(eligible_sessions), "attended_sessions": attended, "excused_sessions": excused,
            "assessment_average": round(float(average), 2) if average is not None else None,
            "assessments": assessment_rows, "eligibility": eligibility, "reasons": reasons,
        })
    return {
        "cohort": {"id": cohort.pk, "name": cohort.name, "branch": cohort.branch.name if cohort.branch_id else "Organization-wide"},
        "requirements": {
            "minimum_attendance": float(requirements.minimum_attendance),
            "minimum_assessment_score": float(requirements.minimum_assessment_score),
            "required_assessments": [{"id": assessment.pk, "title": assessment.title} for assessment in assessments],
        },
        "students": rows,
    }


class GraduationRequirementsView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def get(self, request, cohort_id):
        cohort = self.get_cohort()
        requirements = GraduationRequirements.objects.filter(cohort=cohort).first()
        return Response(GraduationRequirementsSerializer(requirements).data if requirements else None)

    @transaction.atomic
    def put(self, request, cohort_id):
        if not (request.user.is_super_admin() or request.user.is_branch_admin()):
            raise PermissionDenied()
        cohort = self.get_cohort()
        cohort = Cohort.objects.select_for_update().get(pk=cohort.pk)
        requirements = GraduationRequirements.objects.filter(cohort=cohort).first()
        serializer = GraduationRequirementsSerializer(requirements, data=request.data, context={"cohort": cohort})
        serializer.is_valid(raise_exception=True)
        serializer.save(cohort=cohort)
        return Response(serializer.data)


class CohortResultsView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def get(self, request, cohort_id):
        cohort = self.get_cohort()
        requirements = GraduationRequirements.objects.filter(cohort=cohort).first()
        if requirements is None:
            return Response({"cohort": {"id": cohort.pk, "name": cohort.name}, "requirements": None, "students": []})
        return Response(build_graduation_report(cohort, requirements))


class StudentPerformanceView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def get(self, request, cohort_id, student_id):
        cohort = self.get_cohort()
        get_object_or_404(Enrollment, cohort=cohort, student_id=student_id)
        requirements = get_object_or_404(GraduationRequirements, cohort=cohort)
        report = build_graduation_report(cohort, requirements)
        student = next(row for row in report["students"] if row["student"]["id"] == student_id)
        return Response({"cohort": report["cohort"], "requirements": report["requirements"], "student": student})


class CohortResultsFinalizeView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsCohortManager)

    @transaction.atomic
    def post(self, request, cohort_id):
        cohort = self.get_cohort()
        cohort = Cohort.objects.select_for_update().get(pk=cohort.pk)
        requirements = get_object_or_404(GraduationRequirements.objects.select_for_update(), cohort=cohort)
        report = build_graduation_report(cohort, requirements)
        report["finalized_by"] = {"id": request.user.pk, "name": request.user.get_full_name() or request.user.username}
        snapshot = GraduationResultSnapshot.objects.create(cohort=cohort, finalized_by=request.user, report=report)
        return Response({"id": snapshot.pk, "finalized_at": snapshot.finalized_at, "report": snapshot.report}, status=201)


class CohortResultsHistoryView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def get(self, request, cohort_id):
        snapshots = GraduationResultSnapshot.objects.filter(cohort=self.get_cohort())
        return Response([{"id": item.pk, "finalized_at": item.finalized_at, "report": item.report} for item in snapshots])


def certificate_list_queryset():
    return Certificate.objects.select_related("student", "cohort").defer("pdf_data").annotate(
        has_uploaded_pdf=Case(
            When(pdf_data__isnull=False, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )
    )


class CohortCertificateListIssueView(CohortScopeMixin, APIView):
    permission_classes = (IsAuthenticated, IsSessionOperator)

    def get(self, request, cohort_id):
        cohort = self.get_cohort()
        certificates = certificate_list_queryset().filter(cohort=cohort)
        return Response(CertificateSerializer(certificates, many=True, context={"request": request}).data)

    @transaction.atomic
    def post(self, request, cohort_id):
        cohort = self.get_cohort()
        cohort = Cohort.objects.select_for_update().get(pk=cohort.pk)
        serializer = CertificateUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student_id = serializer.validated_data["student"]
        enrollment = Enrollment.objects.select_related("student").filter(cohort=cohort, student_id=student_id).first()
        if enrollment is None:
            raise ValidationError({"student": "Select a student enrolled in this cohort."})
        if Certificate.objects.filter(cohort=cohort, student_id=student_id).exists():
            raise ValidationError({"student": "This student already has a certificate for this cohort."})
        student = enrollment.student
        certificate = Certificate.objects.create(
            cohort=cohort,
            student=student,
            student_name=student.get_full_name() or student.username,
            cohort_name=cohort.name,
            branch_name=student.branch.name if cohort.is_shared else cohort.branch.name,
            pdf_data=serializer.validated_data["file"].read(),
            issued_by=request.user,
        )
        certificate.has_uploaded_pdf = True
        return Response(CertificateSerializer(certificate, context={"request": request}).data, status=201)


class StudentCertificateListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if request.user.application_role != User.ApplicationRole.STUDENT:
            raise PermissionDenied("Only students can access their certificates here.")
        certificates = certificate_list_queryset().filter(student=request.user)
        return Response(CertificateSerializer(certificates, many=True, context={"request": request}).data)


class CertificateDownloadView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request, certificate_id):
        certificate = get_object_or_404(
            Certificate.objects.select_related("student", "cohort__branch"),
            pk=certificate_id,
        )
        user = request.user
        is_owner = user.application_role == User.ApplicationRole.STUDENT and certificate.student.pk == user.pk
        is_admin = user.is_super_admin() or (
            user.is_branch_admin() and not certificate.cohort.is_shared and certificate.cohort.branch.pk == user.branch_id
        )
        is_instructor = user.application_role == User.ApplicationRole.INSTRUCTOR and certificate.cohort.instructor_id == user.pk
        if not (is_owner or is_admin or is_instructor):
            raise PermissionDenied("You cannot download this certificate.")

        if certificate.pdf_data is not None:
            pdf = bytes(certificate.pdf_data)
        else:
            verification_url = request.build_absolute_uri(reverse(
                "certificate-verify",
                kwargs={"verification_code": certificate.verification_code},
            ))
            pdf = render_certificate_pdf(certificate, verification_url)
        response = FileResponse(
            BytesIO(pdf),
            as_attachment=True,
            filename=f"{certificate.certificate_number}.pdf",
            content_type="application/pdf",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class CertificateVerificationView(APIView):
    permission_classes = (AllowAny,)

    def get(self, request, verification_code):
        certificate = Certificate.objects.filter(verification_code=verification_code, pdf_data__isnull=True).first()
        if certificate is None:
            raise NotFound("No certificate matches this verification reference.")
        return Response({
            "valid": True,
            "certificate_number": certificate.certificate_number,
            "recipient_name": certificate.student_name,
            "cohort_name": certificate.cohort_name,
            "branch_name": certificate.branch_name,
            "issued_at": certificate.issued_at.isoformat(),
            "verification_code": str(certificate.verification_code),
        })
