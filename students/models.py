from django.db import models
from django.conf import settings


class Exam(models.Model):
    SCHEDULE_MODE_CHOICES = (
        ('time', 'Time Based'),
        ('difficulty', 'Tough Subject First'),
        ('both', 'Both (Combined)'),
    )
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=200)
    date = models.DateField()
    schedule_mode = models.CharField(max_length=15, choices=SCHEDULE_MODE_CHOICES, default='time')
    hours_per_day = models.FloatField(default=4.0)
    timetable = models.FileField(upload_to='timetables/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} - {self.student.username}"


class Subject(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name='subjects')
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name

    @property
    def total_tasks(self):
        return StudyPlan.objects.filter(subject=self).count()

    @property
    def completed_tasks(self):
        return StudyPlan.objects.filter(subject=self, completed=True).count()

    @property
    def progress_pct(self):
        total = self.total_tasks
        return int((self.completed_tasks / total) * 100) if total > 0 else 0

    @property
    def all_tasks_done(self):
        total = self.total_tasks
        return total > 0 and self.completed_tasks >= total


class SyllabusUpload(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='syllabi')
    file = models.FileField(upload_to='syllabus/')
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = self.file.name
        super().save(*args, **kwargs)


class QuestionPaper(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='question_papers')
    file = models.FileField(upload_to='question_papers/')
    original_name = models.CharField(max_length=255, blank=True)
    year = models.IntegerField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = self.file.name
        super().save(*args, **kwargs)


class StudyPlan(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date = models.DateField()
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    hours = models.FloatField()
    topic = models.CharField(max_length=200, blank=True)
    revision = models.BooleanField(default=False)
    completed = models.BooleanField(default=False)
    time_spent = models.IntegerField(default=0)  # seconds

    def __str__(self):
        return f"{self.date} - {self.subject.name}"


class DailyLog(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date = models.DateField(auto_now_add=True)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    hours_studied = models.FloatField()
    difficulty_rating = models.IntegerField(default=5)  # 1-10
    notes = models.TextField(blank=True)


class Test(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, null=True, blank=True)
    date = models.DateTimeField(auto_now_add=True)
    score = models.FloatField(default=0)
    total_questions = models.IntegerField(default=7)
    total_marks = models.IntegerField(default=50)


class TestQuestion(models.Model):
    PART_CHOICES = (
        ('A', 'Part A (3 marks)'),
        ('B', 'Part B (7 marks)'),
        ('C', 'Part C (20 marks)'),
    )
    SOURCE_CHOICES = (
        ('ai_generated', 'AI Generated'),
        ('previous_year', 'Previous Year'),
    )
    test = models.ForeignKey(Test, on_delete=models.CASCADE, related_name='questions')
    part = models.CharField(max_length=1, choices=PART_CHOICES, default='A')
    source = models.CharField(max_length=15, choices=SOURCE_CHOICES, default='ai_generated')
    question_text = models.TextField()
    option_a = models.TextField()
    option_b = models.TextField()
    option_c = models.TextField()
    option_d = models.TextField()
    correct_option = models.CharField(max_length=1)  # A, B, C, D
    chosen_option = models.CharField(max_length=1, blank=True, null=True)
    marks = models.IntegerField(default=3)


class Achievement(models.Model):
    BADGE_CHOICES = (
        ('first_exam', '📝 First Exam Created'),
        ('first_test', '🧪 First Test Taken'),
        ('perfect_score', '💯 Perfect Score'),
        ('high_scorer', '🌟 High Scorer (80%+)'),
        ('streak_3', '🔥 3-Day Streak'),
        ('streak_7', '🔥 7-Day Streak'),
        ('streak_14', '🔥 14-Day Streak'),
        ('all_tasks', '✅ All Tasks Done'),
        ('plan_master', '📋 Study Plan Generated'),
        ('chat_starter', '🤖 First AI Chat'),
        ('five_tests', '🏆 5 Tests Completed'),
        ('ten_tests', '👑 10 Tests Completed'),
    )
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    badge = models.CharField(max_length=20, choices=BADGE_CHOICES)
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('student', 'badge')

    def __str__(self):
        return f"{self.student.username} — {self.get_badge_display()}"


class StudentNote(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='notes')
    title = models.CharField(max_length=200)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title} — {self.subject.name}"
