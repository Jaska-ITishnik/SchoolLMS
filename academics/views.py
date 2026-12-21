from django.db.models import Prefetch, Q
from django.utils import timezone
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated

from accounts.models import User
from academics.models import (
    ClassMembership,
    CourseOffering,
    Enrollment,
    TeachingAssignment,
)
from academics.serializers import CourseReadSerializer


class CourseReadQuerysetMixin:
    serializer_class = CourseReadSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        today = timezone.localdate()
        current_assignments = TeachingAssignment.objects.filter(
            start_date__lte=today,
        ).filter(Q(end_date__isnull=True) | Q(end_date__gte=today)).select_related('teacher')

        queryset = CourseOffering.objects.filter(
            archived_at__isnull=True,
        ).select_related(
            'subject',
            'school_class',
            'school_class__year',
        ).prefetch_related(
            Prefetch(
                'teaching_assignments',
                queryset=current_assignments,
                to_attr='current_teaching_assignments',
            )
        )

        user = self.request.user
        if user.role == User.Role.PUPIL:
            return queryset.filter(
                enrollments__pupil=user,
                enrollments__status=Enrollment.Status.ACTIVE,
                enrollments__membership__status=ClassMembership.Status.ACTIVE,
            ).distinct()
        if user.role == User.Role.TEACHER:
            return queryset.filter(
                teaching_assignments__teacher=user,
                teaching_assignments__start_date__lte=today,
            ).filter(
                Q(teaching_assignments__end_date__isnull=True)
                | Q(teaching_assignments__end_date__gte=today)
            ).distinct()
        return queryset.none()


class CourseListAPIView(CourseReadQuerysetMixin, ListAPIView):
    pass


class CourseDetailAPIView(CourseReadQuerysetMixin, RetrieveAPIView):
    pass
