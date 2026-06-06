from django.views.generic import DetailView
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Avg
from django.utils import timezone
from .models import Test, TestQuestion, Subject, StudyPlan
from ai_engine.models import ExtractedTopic
from ai_engine.utils import generate_ai_questions
import json


def generate_test_logic(student, subject):
    """Generate a 3-part test (A/B/C) using AI or fallback."""
    questions_data = generate_ai_questions(subject)

    test = Test.objects.create(
        student=student,
        subject=subject,
        total_questions=7,
        total_marks=50
    )

    for q in questions_data:
        TestQuestion.objects.create(
            test=test,
            part=q['part'],
            marks=q['marks'],
            source=q.get('source', 'ai_generated'),
            question_text=q['question'],
            option_a=q['A'],
            option_b=q['B'],
            option_c=q['C'],
            option_d=q['D'],
            correct_option=q['answer']
        )

    return test


class DailyTestView(LoginRequiredMixin, DetailView):
    model = Test
    template_name = 'students/take_test.html'
    context_object_name = 'test'

    def get_queryset(self):
        return Test.objects.filter(student=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        test = self.object
        qs = test.questions.all()
        context['part_a'] = qs.filter(part='A')
        context['part_b'] = qs.filter(part='B')
        context['part_c'] = qs.filter(part='C')
        return context

    def post(self, request, *args, **kwargs):
        test = self.get_object()
        marks_obtained = 0

        for question in test.questions.all():
            chosen = request.POST.get(f"question_{question.id}")
            if chosen:
                question.chosen_option = chosen
                question.save()
                if chosen == question.correct_option:
                    marks_obtained += question.marks

        # Score is now marks-based (out of total_marks)
        test.score = marks_obtained
        test.save()

        # Check and award achievements
        from .achievements import check_and_award
        check_and_award(request.user)

        return redirect('test_results', pk=test.pk)


class TestResultsView(LoginRequiredMixin, DetailView):
    model = Test
    template_name = 'students/test_results.html'
    context_object_name = 'test'

    def get_queryset(self):
        return Test.objects.filter(student=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        test = self.object
        qs = test.questions.all()

        correct = sum(1 for q in qs if q.chosen_option == q.correct_option)
        marks_obtained = sum(q.marks for q in qs if q.chosen_option == q.correct_option)

        context['correct_count'] = correct
        context['marks_obtained'] = marks_obtained
        context['total_marks'] = test.total_marks
        context['pct'] = int((marks_obtained / test.total_marks) * 100) if test.total_marks > 0 else 0
        context['part_a'] = qs.filter(part='A')
        context['part_b'] = qs.filter(part='B')
        context['part_c'] = qs.filter(part='C')

        # Part-wise marks
        for part_key, part_qs in [('a_marks', context['part_a']), ('b_marks', context['part_b']), ('c_marks', context['part_c'])]:
            context[part_key] = sum(q.marks for q in part_qs if q.chosen_option == q.correct_option)

        # Confetti if score >= 80%
        context['show_confetti'] = context['pct'] >= 80

        return context


def start_daily_test(request):
    """Start a test for a random subject (legacy)."""
    subject = Subject.objects.filter(exam__student=request.user).first()
    if not subject:
        messages.error(request, "No subjects found. Create an exam first.")
        return redirect('dashboard')

    test = generate_test_logic(request.user, subject)
    return redirect('take_test', pk=test.pk)


@login_required
def start_today_test(request):
    """Generate a test based on today's completed study portions (from dashboard)."""
    today = timezone.now().date()
    # Find subjects that have at least one completed plan today
    completed_plans = StudyPlan.objects.filter(
        student=request.user, date=today, completed=True
    ).select_related('subject')

    if not completed_plans.exists():
        messages.error(request, "Complete at least one study portion today before taking the test.")
        return redirect('dashboard')

    # Pick the subject with the most completed portions today
    from django.db.models import Count
    subject_counts = (
        completed_plans
        .values('subject')
        .annotate(cnt=Count('id'))
        .order_by('-cnt')
    )
    subject_pk = subject_counts.first()['subject']
    subject = get_object_or_404(Subject, pk=subject_pk, exam__student=request.user)

    test = generate_test_logic(request.user, subject)
    messages.success(request, f"Test started for {subject.name} based on today's completed portions!")
    return redirect('take_test', pk=test.pk)


def start_subject_test(request, subject_pk):
    """Start a test for a specific subject — only if all tasks are done."""
    subject = get_object_or_404(Subject, pk=subject_pk, exam__student=request.user)

    if not subject.all_tasks_done:
        messages.error(request, f"Complete all study tasks for {subject.name} before taking the test.")
        return redirect('progress')

    test = generate_test_logic(request.user, subject)
    return redirect('take_test', pk=test.pk)


def progress_view(request):
    """Subject-wise progress analytics with charts data."""
    subjects = Subject.objects.filter(exam__student=request.user)
    subjects_data = []
    total_tasks = 0
    total_completed = 0

    for subj in subjects:
        t = subj.total_tasks
        c = subj.completed_tasks
        total_tasks += t
        total_completed += c
        tests = Test.objects.filter(student=request.user, subject=subj)
        avg = tests.aggregate(avg=Avg('score'))['avg']
        subjects_data.append({
            'subject': subj,
            'total': t,
            'completed': c,
            'pct': subj.progress_pct,
            'tests_count': tests.count(),
            'avg_score': avg,
            'test_unlocked': subj.all_tasks_done,
        })

    overall_pct = int((total_completed / total_tasks) * 100) if total_tasks > 0 else 0

    all_tests = Test.objects.filter(student=request.user).order_by('date')
    test_dates = [t.date.strftime('%b %d') for t in all_tests]
    test_scores = [round(t.score, 1) for t in all_tests]

    subject_names = [s['subject'].name for s in subjects_data]
    subject_pcts = [s['pct'] for s in subjects_data]

    context = {
        'subjects_data': subjects_data,
        'total_tasks': total_tasks,
        'total_completed': total_completed,
        'overall_pct': overall_pct,
        'total_tests': all_tests.count(),
        'avg_score': all_tests.aggregate(avg=Avg('score'))['avg'] or 0,
        'test_dates': json.dumps(test_dates),
        'test_scores': json.dumps(test_scores),
        'subject_names': json.dumps(subject_names),
        'subject_pcts': json.dumps(subject_pcts),
    }
    return render(request, 'students/progress.html', context)
