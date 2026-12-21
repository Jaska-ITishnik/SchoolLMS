from rest_framework import serializers

from academics.models import CourseOffering


class CourseReadSerializer(serializers.ModelSerializer):
    subject = serializers.CharField(source='subject.title', read_only=True)
    school_class = serializers.SerializerMethodField()
    teacher = serializers.SerializerMethodField()
    year = serializers.CharField(source='school_class.year.label', read_only=True)

    class Meta:
        model = CourseOffering
        fields = ('id', 'subject', 'school_class', 'teacher', 'year')
        read_only_fields = fields

    def get_school_class(self, course) -> str:
        return f'{course.school_class.grade_level}-{course.school_class.section}'

    def get_teacher(self, course) -> str | None:
        assignments = getattr(course, 'current_teaching_assignments', ())
        if not assignments:
            return None
        teacher = assignments[0].teacher
        return teacher.get_full_name() or teacher.username
