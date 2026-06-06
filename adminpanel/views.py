from django.views.generic import TemplateView, ListView, View
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.db.models import Avg, Count, Sum, Q
from datetime import timedelta

from students.models import Exam, Test, StudyPlan, DailyLog, Subject, SyllabusUpload
from ai_engine.models import ChatHistory
from .models import StudentMessage

User = get_user_model()


class AdminRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_staff


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    template_name = 'adminpanel/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_page'] = 'dashboard'
        today = timezone.now().date()
        week_ago = today - timedelta(days=7)

        students = User.objects.filter(role='student')
        context['total_students'] = students.count()
        context['total_exams'] = Exam.objects.count()
        context['avg_score'] = Test.objects.aggregate(Avg('score'))['score__avg'] or 0
        context['chat_interactions'] = ChatHistory.objects.count()
        context['new_students_week'] = students.filter(date_joined__date__gte=week_ago).count()
        context['active_students_week'] = DailyLog.objects.filter(
            date__gte=week_ago
        ).values('student').distinct().count()
        context['total_tests'] = Test.objects.count()
        context['unread_messages'] = StudentMessage.objects.filter(is_read=False).count()
        context['recent_users'] = students.order_by('-date_joined')[:5]
        context['recent_tests'] = Test.objects.select_related('student').order_by('-date')[:5]

        # Weekly score averages for chart
        weekly_scores = []
        weekly_labels = []
        for i in range(6, -1, -1):
            day = today - timedelta(days=i)
            avg = Test.objects.filter(date__date=day).aggregate(Avg('score'))['score__avg']
            weekly_scores.append(round(avg, 1) if avg else 0)
            weekly_labels.append(day.strftime('%a'))
        context['weekly_scores'] = weekly_scores
        context['weekly_labels'] = weekly_labels

        return context


class StudentAnalyticsView(AdminRequiredMixin, TemplateView):
    template_name = 'adminpanel/student_analytics.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_page'] = 'students'
        students = User.objects.filter(role='student').order_by('username')
        context['students'] = students

        student_id = self.request.GET.get('student_id') or self.kwargs.get('pk')
        if student_id:
            student = get_object_or_404(User, pk=student_id, role='student')
            student = get_object_or_404(User, pk=student_id, role='student')
            context['selected_student'] = student
            context['selected_pk'] = student.pk

            # Study progress
            total_plans = StudyPlan.objects.filter(student=student).count()
            completed_plans = StudyPlan.objects.filter(student=student, completed=True).count()
            context['total_plans'] = total_plans
            context['completed_plans'] = completed_plans
            context['progress_pct'] = round((completed_plans / total_plans * 100) if total_plans > 0 else 0, 1)

            # Study streak
            today = timezone.now().date()
            streak = 0
            check_date = today
            while True:
                has_log = DailyLog.objects.filter(student=student, date=check_date).exists()
                if has_log:
                    streak += 1
                    check_date -= timedelta(days=1)
                else:
                    break
            context['study_streak'] = streak

            # Tests
            tests = Test.objects.filter(student=student).order_by('-date')
            context['tests'] = tests
            context['tests_count'] = tests.count()

            # Weekly study hours for performance graph
            weekly_hours = []
            weekly_labels = []
            for i in range(6, -1, -1):
                day = today - timedelta(days=i)
                total = DailyLog.objects.filter(
                    student=student, date=day
                ).aggregate(Sum('hours_studied'))['hours_studied__sum'] or 0
                weekly_hours.append(round(total, 1))
                weekly_labels.append(day.strftime('%a'))
            context['weekly_hours'] = weekly_hours
            context['weekly_labels'] = weekly_labels

            # Test scores for chart
            test_scores = list(tests.values_list('score', flat=True)[:10])
            test_dates = [t.date.strftime('%b %d') for t in tests[:10]]
            context['test_scores'] = list(reversed(test_scores))
            context['test_dates'] = list(reversed(test_dates))

        return context


class ChatHistoryView(AdminRequiredMixin, TemplateView):
    template_name = 'adminpanel/chat_history.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_page'] = 'chat'
        context['students'] = User.objects.filter(role='student').order_by('username')

        student_id = self.request.GET.get('student_id')
        if student_id:
            student = get_object_or_404(User, pk=student_id, role='student')
            context['selected_student'] = student
            context['chats'] = ChatHistory.objects.filter(user=student).order_by('timestamp')
        return context


class FileUploadsView(AdminRequiredMixin, TemplateView):
    template_name = 'adminpanel/file_uploads.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_page'] = 'files'
        context['students'] = User.objects.filter(role='student').order_by('username')

        student_id = self.request.GET.get('student_id')
        if student_id:
            student = get_object_or_404(User, pk=student_id, role='student')
            context['selected_student'] = student
            subjects = Subject.objects.filter(exam__student=student)
            context['syllabi'] = SyllabusUpload.objects.filter(
                subject__in=subjects
            ).select_related('subject').order_by('-uploaded_at')
        return context


class MessagesView(AdminRequiredMixin, TemplateView):
    template_name = 'adminpanel/messages.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_page'] = 'messages'
        context['messages_list'] = StudentMessage.objects.select_related('student').all()
        context['unread_count'] = StudentMessage.objects.filter(is_read=False).count()
        return context


class MarkMessageReadView(AdminRequiredMixin, View):
    def post(self, request, pk):
        msg = get_object_or_404(StudentMessage, pk=pk)
        msg.is_read = True
        msg.save()
        return redirect('admin_messages')
