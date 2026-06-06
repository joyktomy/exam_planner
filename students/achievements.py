"""Achievement badge awarding logic."""
from .models import Achievement, Test, StudyPlan, Exam
from ai_engine.models import ChatHistory


def check_and_award(user):
    """Check all badge conditions and award any new ones."""
    earned = set(Achievement.objects.filter(student=user).values_list('badge', flat=True))

    def award(badge):
        if badge not in earned:
            Achievement.objects.create(student=user, badge=badge)
            earned.add(badge)

    # First exam created
    if Exam.objects.filter(student=user).exists():
        award('first_exam')

    # First test taken
    test_count = Test.objects.filter(student=user).count()
    if test_count >= 1:
        award('first_test')
    if test_count >= 5:
        award('five_tests')
    if test_count >= 10:
        award('ten_tests')

    # Perfect score (100%)
    if Test.objects.filter(student=user).exists():
        for t in Test.objects.filter(student=user):
            if t.total_marks > 0 and t.score >= t.total_marks:
                award('perfect_score')
                break

    # High scorer (80%+)
    if Test.objects.filter(student=user).exists():
        for t in Test.objects.filter(student=user):
            if t.total_marks > 0 and (t.score / t.total_marks) >= 0.8:
                award('high_scorer')
                break

    # Study streak
    from django.utils import timezone
    from .models import DailyLog
    today = timezone.now().date()
    streak = 0
    check_date = today
    while DailyLog.objects.filter(student=user, date=check_date).exists():
        streak += 1
        check_date -= timezone.timedelta(days=1)

    if streak >= 3:
        award('streak_3')
    if streak >= 7:
        award('streak_7')
    if streak >= 14:
        award('streak_14')

    # All tasks completed for any subject
    total_plans = StudyPlan.objects.filter(student=user).count()
    completed_plans = StudyPlan.objects.filter(student=user, completed=True).count()
    if total_plans > 0 and completed_plans >= total_plans:
        award('all_tasks')

    # Study plan generated
    if StudyPlan.objects.filter(student=user).exists():
        award('plan_master')

    # First AI chat
    if ChatHistory.objects.filter(user=user).exists():
        award('chat_starter')
