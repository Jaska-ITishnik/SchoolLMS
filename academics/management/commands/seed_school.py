import os
from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from academics.membership_services import assign_pupil_to_class
from academics.models import (
    AcademicYear,
    ClassMembership,
    CourseOffering,
    SchoolClass,
    Subject,
    TeachingAssignment,
    Term,
)
from academics.services import assign_teacher_to_course


class Command(BaseCommand):
    help = 'Create the repeatable synthetic school dataset for local development.'

    year_label = '2026–2027 Synthetic'
    pupil_class_codes = {
        'seed-pupil-1': 'A',
        'seed-pupil-2': 'A',
        'seed-pupil-3': 'B',
        'seed-pupil-4': 'B',
    }
    subjects = (
        ('SEED-MATH', 'Matematika', 'seed-teacher-1'),
        ('SEED-ENG', 'Ingliz tili', 'seed-teacher-2'),
        ('SEED-SCI', 'Tabiiy fanlar', 'seed-teacher-1'),
        ('SEED-HIST', 'Tarix', 'seed-teacher-2'),
    )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('seed_school faqat DEBUG yoqilgan development/test muhitida ishlaydi.')

        with transaction.atomic():
            year = self._seed_year()
            terms = self._seed_terms(year)
            classes = self._seed_classes(year)
            subjects = self._seed_subjects()
            teachers = self._seed_users(
                (('seed-teacher-1', get_user_model().Role.TEACHER),
                 ('seed-teacher-2', get_user_model().Role.TEACHER)),
                'SEED_TEACHER_PASSWORD',
            )
            pupils = self._seed_users(
                ((username, get_user_model().Role.PUPIL) for username in self.pupil_class_codes),
                'SEED_PUPIL_PASSWORD',
            )

            self._seed_offerings_and_assignments(classes, subjects, teachers)
            self._seed_memberships(classes, pupils)

        self.stdout.write(self.style.SUCCESS(
            f'Synthetic seed tayyor: 1 yil, {len(terms)} chorak, 2 sinf, '
            '2 teacher, 4 pupil, 4 fan.'
        ))

    def _seed_year(self):
        year, _ = AcademicYear.objects.get_or_create(
            label=self.year_label,
            defaults={
                'start_date': date(2026, 8, 1),
                'end_date': date(2027, 6, 30),
                'status': AcademicYear.Status.ACTIVE,
            },
        )
        if year.start_date != date(2026, 8, 1) or year.end_date != date(2027, 6, 30):
            raise CommandError(f'{self.year_label} mavjud, lekin sanalari kutilgan qiymatga mos emas.')
        return year

    def _seed_terms(self, year):
        ranges = (
            (1, date(2026, 8, 1), date(2026, 10, 31)),
            (2, date(2026, 11, 1), date(2027, 1, 31)),
            (3, date(2027, 2, 1), date(2027, 3, 31)),
            (4, date(2027, 4, 1), date(2027, 6, 30)),
        )
        terms = []
        for order, start_date, end_date in ranges:
            term, _ = Term.objects.get_or_create(
                year=year,
                order=order,
                defaults={
                    'start_date': start_date,
                    'end_date': end_date,
                    'status': Term.Status.PLANNED,
                },
            )
            if term.start_date != start_date or term.end_date != end_date:
                raise CommandError(f'{order}-chorak sanalari seed kutilmalariga mos emas.')
            terms.append(term)
        return terms

    def _seed_classes(self, year):
        classes = {}
        for section in ('A', 'B'):
            school_class, _ = SchoolClass.objects.get_or_create(
                year=year,
                grade_level=7,
                section=section,
            )
            classes[section] = school_class
        return classes

    def _seed_subjects(self):
        result = {}
        for code, title, _ in self.subjects:
            subject, _ = Subject.objects.get_or_create(code=code, defaults={'title': title})
            if subject.title != title:
                raise CommandError(f'{code} kodi allaqachon boshqa fan nomi bilan ishlatilgan.')
            result[code] = subject
        return result

    def _seed_users(self, accounts, password_env):
        User = get_user_model()
        password = os.environ.get(password_env)
        result = {}
        for username, role in accounts:
            user = User.objects.filter(username=username).first()
            if user is None:
                if not password:
                    raise CommandError(
                        f'{username} yaratilishi uchun {password_env} muhit o‘zgaruvchisini bering.'
                    )
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    role=role,
                )
            elif user.role != role or not user.is_active:
                raise CommandError(f'{username} seed hisobi faol va {role} rolida bo‘lishi kerak.')
            result[username] = user
        return result

    def _seed_offerings_and_assignments(self, classes, subjects, teachers):
        start_date = date(2026, 8, 1)
        for section, school_class in classes.items():
            for code, _, teacher_username in self.subjects:
                course, _ = CourseOffering.objects.get_or_create(
                    school_class=school_class,
                    subject=subjects[code],
                )
                if course.archived_at is not None:
                    raise CommandError(f'{course} seed kursi arxivlangan; assignment yaratilmaydi.')

                teacher = teachers[teacher_username]
                existing = TeachingAssignment.objects.filter(
                    course=course,
                    end_date__isnull=True,
                ).first()
                if existing and existing.teacher_id == teacher.pk and existing.start_date == start_date:
                    continue
                overlaps = TeachingAssignment.objects.filter(course=course, end_date__isnull=True)
                if overlaps.exists():
                    raise CommandError(f'{course} uchun boshqa faol assignment bor; seed uni o‘zgartirmadi.')
                assign_teacher_to_course(
                    course=course,
                    teacher=teacher,
                    start_date=start_date,
                    can_grade=True,
                )

    def _seed_memberships(self, classes, pupils):
        for username, section in self.pupil_class_codes.items():
            pupil = pupils[username]
            active = ClassMembership.objects.filter(
                pupil=pupil,
                status=ClassMembership.Status.ACTIVE,
            ).first()
            if active:
                if active.school_class_id != classes[section].pk:
                    raise CommandError(
                        f'{username} seed sinfidan boshqa faol sinfda; mavjud tarix o‘zgartirilmadi.'
                    )
                continue
            assign_pupil_to_class(
                pupil=pupil,
                school_class=classes[section],
                start_date=date(2026, 8, 1),
            )
