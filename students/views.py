from django.views.generic import TemplateView, CreateView, DetailView, FormView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.urls import reverse_lazy, reverse
from django.shortcuts import redirect, get_object_or_404, render
from django.contrib import messages
from django.utils import timezone
from .models import Exam, StudyPlan, DailyLog, Test, Subject, SyllabusUpload, QuestionPaper
from .forms import ExamForm, SubjectForm, SyllabusUploadForm, QuestionPaperForm
from ai_engine.utils import extract_text_from_pdf, analyze_and_store_topics, generate_study_plan_logic, parse_timetable_pdf
from adminpanel.models import StudentMessage


class HomePageView(TemplateView):
    template_name = 'home.html'


class StudentDashboardView(LoginRequiredMixin, TemplateView):
    template_name = 'students/dashboard.html'
    login_url = '/accounts/login/'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_staff:
            return redirect('admin_dashboard')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        today = timezone.now().date()

        # Exams ordered by date
        exams = Exam.objects.filter(student=user).order_by('date')
        context['exams'] = exams

        # Next exam date for countdown
        upcoming = exams.filter(date__gte=today).first()
        if upcoming:
            context['next_exam_date'] = upcoming.date

        # Study plans for today only
        today_plans = StudyPlan.objects.filter(
            student=user, date=today
        ).order_by('subject__name')
        context['study_plans'] = today_plans

        # Build context for today's plans: hourly portions (topics) + QP questions (separate)
        from ai_engine.models import ExtractedTopic
        import re as _qre

        ORDINALS = ['First', 'Second', 'Third', 'Fourth', 'Fifth',
                    'Sixth', 'Seventh', 'Eighth', 'Ninth', 'Tenth']

        # Words that signal a question (not a chapter title)
        _Q_STARTS = _qre.compile(
            r'^(explain|describe|write|list|what|how|why|define|state|compare|'
            r'differentiate|distinguish|illustrate|demonstrate|show|discuss|find|calculate|'
            r'mention|evaluate|outline|examine|analyse|analyze|prove|draw|derive|enlist)',
            _qre.IGNORECASE
        )

        # Broad junk: exam-paper headers, university metadata, document boilerplate
        _JUNK = _qre.compile(
            r'(?:'
            # Semester / part labels
            r'(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+)\s*semester|'
            r'part [a-d]|section [a-d]|'
            # Exam metadata
            r'examination|maximum marks?|time\s*:|answer all|all questions?|q\.|reg\.?\s*no|\d+\s*marks|'
            r'march|june|april|november|october|bs\.?c|cbcs|core course|'
            # University document headers & boilerplate
            r'university|faculty|board of studies|priyadarshini|mahatma|gandhi|'
            r'kattayam|trivandrum|thrissur|kozhikode|calicut|ernakulam|malappuram|palakkad|'
            r'prepared by|prepared for|page no|page\s*\d|contents|acknowledgement|'
            r'registrar|syndicate|academic council|dean|principal|'
            r'programme objective|course design|duration of course|sem title|'
            r'scope of study|introduction to programme|complementary|vocational|'
            r'may \d{4}|\b\d{4}\b|model [i]+|credit|scheme|'
            # Short standalone words that aren't topics
            r'^(scope|introduction|model|credit|scheme|design|acknowledgement|foreword)$'
            r')',
            _qre.IGNORECASE
        )

        def _classify_topics(subject):
            """Split ExtractedTopics into (syllabus_topics, questions)."""
            all_t = list(
                ExtractedTopic.objects.filter(subject=subject).order_by('-weightage')
            )
            topics, questions = [], []
            seen = set()
            for t in all_t:
                name = t.name.strip()
                # Skip very short, very long, or duplicate entries
                if len(name) < 4 or len(name) > 80:
                    continue
                norm = name.lower()
                if norm in seen:
                    continue
                seen.add(norm)
                # Skip junk / metadata lines
                if _JUNK.search(name):
                    continue
                # Skip question lines
                if name.endswith('?') or _Q_STARTS.match(name):
                    questions.append(name)
                else:
                    topics.append(name)
            return topics, questions

        def _extract_qp_questions(subject, max_q=8):
            """Try to extract questions directly from question paper PDFs (text-based only)."""
            Q_PATS = [
                _qre.compile(r'^\s*(?:Q\.?\s*\d+[\.\)]|\d{1,2}[\.\)])\s+(.{10,220})', _qre.IGNORECASE),
                _qre.compile(r'^(.{15,220}\?)\s*$'),
                _qre.compile(r'^\s*(?:\([a-d]\)|[a-d][\.\)])\s+(.{10,180})$', _qre.IGNORECASE),
            ]
            questions, seen = [], set()
            for qp in QuestionPaper.objects.filter(subject=subject):
                try:
                    text = extract_text_from_pdf(qp.file.path)
                    if not text or len(text.strip()) < 50:
                        continue  # scanned PDF, skip
                    for line in text.split('\n'):
                        line = line.strip()
                        if not line or len(line) < 12 or len(line) > 250:
                            continue
                        for pat in Q_PATS:
                            m = pat.match(line)
                            if m:
                                groups = [g for g in m.groups() if g]
                                q = (groups[-1].strip() if groups else line).strip()
                                norm = _qre.sub(r'\s+', ' ', q.lower())
                                if norm not in seen:
                                    seen.add(norm)
                                    questions.append(q)
                                break
                        if len(questions) >= max_q:
                            break
                except Exception:
                    pass
                if len(questions) >= max_q:
                    break
            return questions

        def _match_questions_to_slots(portions, all_questions, max_per_slot=3):
            """Assign each question to the best-matching slot by keyword overlap."""
            def _kw(text):
                return set(w.lower() for w in _qre.findall(r'\b[a-zA-Z]{3,}\b', text))

            # Score each question against each slot
            assigned = set()
            slot_questions = [[] for _ in portions]

            for slot_idx, portion in enumerate(portions):
                slot_kw = set()
                for topic in portion['topics']:
                    slot_kw.update(_kw(topic))

                scored = []
                for q_idx, q in enumerate(all_questions):
                    if q_idx in assigned:
                        continue
                    overlap = len(slot_kw & _kw(q))
                    if overlap >= 1:
                        scored.append((overlap, q_idx, q))

                scored.sort(key=lambda x: -x[0])
                for _, q_idx, q in scored[:max_per_slot]:
                    slot_questions[slot_idx].append(q)
                    assigned.add(q_idx)

            # Any unassigned questions: round-robin distribute to slots
            remaining = [q for i, q in enumerate(all_questions) if i not in assigned]
            for i, q in enumerate(remaining):
                target = i % len(portions)
                if len(slot_questions[target]) < max_per_slot:
                    slot_questions[target].append(q)

            return slot_questions

        study_plans_with_portions = []
        for plan in today_plans:
            total_hours = int(plan.hours) if plan.hours >= 1 else 1

            # ── Step 1: Classify extracted topics into chapter-names vs questions ──
            syllabus_topics, inline_questions = _classify_topics(plan.subject)

            # ── Step 2: Build hourly slots ──
            portions = []
            if syllabus_topics:
                # Happy path: we have real chapter names from syllabus
                per_slot = max(1, len(syllabus_topics) // total_hours)
                for slot in range(total_hours):
                    start = slot * per_slot
                    end = start + per_slot if slot < total_hours - 1 else len(syllabus_topics)
                    label = ORDINALS[slot] if slot < len(ORDINALS) else f"Slot {slot+1}"
                    portions.append({
                        'label': label,
                        'slot_index': slot,
                        'duration': 1,
                        'topics': syllabus_topics[start:end],
                        'questions': [],
                    })
            elif inline_questions:
                # Fallback A: syllabus PDF only has Q&A content — distribute questions as study topics
                per_slot = max(1, len(inline_questions) // total_hours)
                for slot in range(total_hours):
                    start = slot * per_slot
                    end = start + per_slot if slot < total_hours - 1 else len(inline_questions)
                    label = ORDINALS[slot] if slot < len(ORDINALS) else f"Slot {slot+1}"
                    # Show trimmed question text as topic pill (remove trailing ?)
                    slot_topics = [q.rstrip('?').strip() for q in inline_questions[start:end]]
                    portions.append({
                        'label': label,
                        'slot_index': slot,
                        'duration': 1,
                        'topics': slot_topics,
                        'questions': [],
                    })
            else:
                # Fallback B: nothing at all — create empty slots per hour
                for slot in range(total_hours):
                    label = ORDINALS[slot] if slot < len(ORDINALS) else f"Slot {slot+1}"
                    portions.append({
                        'label': label,
                        'slot_index': slot,
                        'duration': 1,
                        'topics': [plan.topic] if plan.topic else ['Upload & Re-analyze syllabus to see topics'],
                        'questions': [],
                    })

            # ── Step 3: Get questions (QP PDFs → fallback to inline_questions) ──
            all_questions = _extract_qp_questions(plan.subject)
            if not all_questions:
                all_questions = inline_questions  # from curriculum doc

            # ── Step 4: Assign questions to their best-matching slot ──
            if all_questions and portions:
                matched = _match_questions_to_slots(portions, all_questions, max_per_slot=3)
                for i, slot_q in enumerate(matched):
                    portions[i]['questions'] = slot_q

            study_plans_with_portions.append({
                'plan': plan,
                'portions': portions,
            })
        context['study_plans_with_portions'] = study_plans_with_portions





        # Subjects with at least one completed plan today (for "Take Today's Test" button)
        completed_today = today_plans.filter(completed=True)
        context['today_has_completed'] = completed_today.exists()
        # First completed subject's pk for the test link
        first_done = completed_today.first()
        context['today_test_subject_pk'] = first_done.subject.pk if first_done else None


        # Progress percentage
        total_plans = StudyPlan.objects.filter(student=user).count()
        completed_plans = StudyPlan.objects.filter(student=user, completed=True).count()
        context['progress_pct'] = int((completed_plans / total_plans) * 100) if total_plans > 0 else 0

        # Study streak (consecutive days with logs)
        streak = 0
        check_date = today
        while DailyLog.objects.filter(student=user, date=check_date).exists():
            streak += 1
            check_date -= timezone.timedelta(days=1)
        context['streak'] = streak

        # Recent tests
        context['recent_tests'] = Test.objects.filter(student=user).order_by('-date')[:5]

        # Motivational quote (changes daily)
        import random
        quotes = [
            ("The secret of getting ahead is getting started.", "Mark Twain"),
            ("It does not matter how slowly you go as long as you do not stop.", "Confucius"),
            ("Success is the sum of small efforts, repeated day in and day out.", "Robert Collier"),
            ("The expert in anything was once a beginner.", "Helen Hayes"),
            ("Don't watch the clock; do what it does. Keep going.", "Sam Levenson"),
            ("Education is the passport to the future.", "Malcolm X"),
            ("The more that you read, the more things you will know.", "Dr. Seuss"),
            ("Believe you can and you're halfway there.", "Theodore Roosevelt"),
            ("Study hard, for the well is deep, and our brains are shallow.", "Richard Baxter"),
            ("The beautiful thing about learning is that no one can take it away from you.", "B.B. King"),
        ]
        random.seed(today.toordinal())
        context['quote'], context['quote_author'] = random.choice(quotes)

        # Today's Focus — today's incomplete tasks only (no duplicates)
        context['focus_tasks'] = today_plans.filter(completed=False)

        # Notification count — pending tasks + upcoming exams in 3 days
        pending_tasks = StudyPlan.objects.filter(student=user, completed=False, date__lte=today).count()
        upcoming_3d = exams.filter(date__gte=today, date__lte=today + timezone.timedelta(days=3)).count()
        context['notif_count'] = pending_tasks + upcoming_3d

        # All exam countdowns
        context['exam_countdowns'] = []
        for exam in exams.filter(date__gte=today):
            days_left = (exam.date - today).days
            context['exam_countdowns'].append({
                'name': exam.name,
                'date': exam.date,
                'days': days_left,
                'pk': exam.pk,
            })

        # Achievements
        from .achievements import check_and_award
        from .models import Achievement
        check_and_award(user)
        earned = Achievement.objects.filter(student=user).order_by('-earned_at')
        context['badges'] = earned
        context['badge_count'] = earned.count()
        context['all_badges'] = Achievement.BADGE_CHOICES

        # Performance chart — last 7 days of test scores + study hours
        import json as _json
        chart_labels = []
        chart_scores = []
        chart_hours = []
        for i in range(6, -1, -1):
            day = today - timezone.timedelta(days=i)
            chart_labels.append(day.strftime('%a %d'))
            # Average test score that day (0 if none)
            day_tests = Test.objects.filter(student=user, date=day)
            if day_tests.exists():
                avg = sum(t.score for t in day_tests) / day_tests.count()
            else:
                avg = 0
            chart_scores.append(round(avg, 1))
            # Completed study hours that day
            day_plans = StudyPlan.objects.filter(student=user, date=day, completed=True)
            hrs = sum(p.hours for p in day_plans)
            chart_hours.append(round(hrs, 1))
        context['chart_labels'] = _json.dumps(chart_labels)
        context['chart_scores'] = _json.dumps(chart_scores)
        context['chart_hours'] = _json.dumps(chart_hours)
        # Flag: has any real data
        context['chart_has_data'] = any(v > 0 for v in chart_scores + chart_hours)

        return context


class ExamCreateView(LoginRequiredMixin, CreateView):
    model = Exam
    form_class = ExamForm
    template_name = 'students/exam_form.html'

    def form_valid(self, form):
        form.instance.student = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, f"Exam '{self.object.name}' created! Now add your subjects.")
        return response

    def get_success_url(self):
        return reverse('exam_detail', kwargs={'pk': self.object.pk})


class ExamDetailView(LoginRequiredMixin, DetailView):
    model = Exam
    template_name = 'students/exam_detail.html'

    def get_queryset(self):
        return Exam.objects.filter(student=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['subject_form'] = SubjectForm()
        context['syllabus_form'] = SyllabusUploadForm()
        context['qp_form'] = QuestionPaperForm()
        return context


def add_subject(request, pk):
    exam = get_object_or_404(Exam, pk=pk, student=request.user)
    if request.method == 'POST':
        form = SubjectForm(request.POST)
        if form.is_valid():
            subject = form.save(commit=False)
            subject.exam = exam
            subject.save()
            messages.success(request, f"Subject '{subject.name}' added.")
    return redirect('exam_detail', pk=pk)


def upload_syllabus(request, subject_pk):
    subject = get_object_or_404(Subject, pk=subject_pk, exam__student=request.user)
    if request.method == 'POST':
        files = request.FILES.getlist('file')
        count = 0
        for f in files:
            syllabus = SyllabusUpload(subject=subject, file=f)
            syllabus.save()

            # Trigger AI Processing
            text = extract_text_from_pdf(syllabus.file)
            analyze_and_store_topics(text, subject)
            count += 1

        if count:
            messages.success(request, f"{count} syllabus file(s) uploaded and analyzed by AI.")
    return redirect('exam_detail', pk=subject.exam.pk)


def upload_question_paper(request, subject_pk):
    subject = get_object_or_404(Subject, pk=subject_pk, exam__student=request.user)
    if request.method == 'POST':
        files = request.FILES.getlist('file')
        year = request.POST.get('year')
        count = 0
        for f in files:
            qp = QuestionPaper(
                subject=subject,
                file=f,
                year=int(year) if year else None,
            )
            qp.save()

            # If it's a PDF, analyze it for topics too
            if f.name.lower().endswith('.pdf'):
                text = extract_text_from_pdf(qp.file)
                if text:
                    analyze_and_store_topics(text, subject)
            count += 1

        if count:
            messages.success(request, f"{count} question paper(s) uploaded for {subject.name}.")
    return redirect('exam_detail', pk=subject.exam.pk)


def generate_plan(request, pk):
    exam = get_object_or_404(Exam, pk=pk, student=request.user)
    success = generate_study_plan_logic(request.user, exam)
    if success:
        messages.success(request, "✅ Study Plan generated! Here's your plan for today.")
    else:
        messages.error(request, "Could not generate plan. Check exam date or subjects.")
    return redirect('dashboard')


@login_required
def reanalyze_subject(request, pk):
    """Re-run syllabus topic extraction for a subject using the latest AI logic."""
    subject = get_object_or_404(Subject, pk=pk, exam__student=request.user)
    syllabuses = SyllabusUpload.objects.filter(subject=subject)
    if not syllabuses.exists():
        messages.warning(request, f"No syllabus files uploaded for '{subject.name}'. Please upload a PDF first.")
        return redirect('exam_detail', pk=subject.exam.pk)

    combined_text = ""
    for syl in syllabuses:
        text = extract_text_from_pdf(syl.file.path)
        if text:
            combined_text += text + "\n"

    if combined_text.strip():
        analyze_and_store_topics(combined_text, subject)
        from ai_engine.models import ExtractedTopic
        count = ExtractedTopic.objects.filter(subject=subject).count()
        messages.success(request, f"Re-analyzed '{subject.name}': found {count} topics from syllabus.")
    else:
        messages.error(request, f"Could not extract text from syllabus PDFs for '{subject.name}'.")

    return redirect('exam_detail', pk=subject.exam.pk)




def upload_timetable(request, pk):
    """Upload a timetable PDF, parse subjects & dates, then auto-generate study plan."""
    exam = get_object_or_404(Exam, pk=pk, student=request.user)
    if request.method == 'POST':
        file = request.FILES.get('timetable')
        if file:
            exam.timetable = file
            exam.save()
            subjects_created, last_date = parse_timetable_pdf(exam)
            if subjects_created:
                subj_names = ', '.join(s.name for s in subjects_created)
                messages.success(request, f"Timetable analyzed! Added {len(subjects_created)} subject(s): {subj_names}")
                # Auto-generate study plan
                success = generate_study_plan_logic(request.user, exam)
                if success:
                    messages.success(request, "Study plan auto-generated from timetable!")
            else:
                messages.warning(request, "Timetable uploaded but no subjects could be extracted. Try adding subjects manually.")
        else:
            messages.error(request, "Please select a file to upload.")
    return redirect('exam_detail', pk=pk)


def toggle_task(request, plan_pk):
    """Toggle a study plan task as completed/uncompleted via AJAX or redirect."""
    plan = get_object_or_404(StudyPlan, pk=plan_pk, student=request.user)
    plan.completed = not plan.completed
    plan.save()
    messages.success(request, f"{'Completed' if plan.completed else 'Uncompleted'}: {plan.subject.name}")
    return redirect('dashboard')


@login_required
def delete_exam(request, pk):
    """Delete an exam created by the student."""
    exam = get_object_or_404(Exam, pk=pk, student=request.user)
    if request.method == 'POST':
        exam_name = exam.name
        exam.delete()
        messages.success(request, f"Exam '{exam_name}' has been deleted.")
    return redirect('dashboard')


def send_message(request):
    if request.method == 'POST':
        subject = request.POST.get('subject', '').strip()
        message_text = request.POST.get('message', '').strip()
        if subject and message_text:
            StudentMessage.objects.create(
                student=request.user,
                subject=subject,
                message=message_text,
            )
            messages.success(request, "Your message has been sent to the admin!")
        else:
            messages.error(request, "Please fill in both the subject and message.")
    return redirect('dashboard')


from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required

@login_required
def account_settings(request):
    user = request.user
    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'profile':
            new_email = request.POST.get('email', '').strip()
            new_first = request.POST.get('first_name', '').strip()
            new_last = request.POST.get('last_name', '').strip()
            pic = request.FILES.get('profile_picture')

            if new_email:
                user.email = new_email
            user.first_name = new_first
            user.last_name = new_last
            if pic:
                user.profile_picture = pic
            user.save()
            messages.success(request, "Profile updated successfully!")

        elif action == 'password':
            current_pw = request.POST.get('current_password', '')
            new_pw = request.POST.get('new_password', '')
            confirm_pw = request.POST.get('confirm_password', '')

            if not user.check_password(current_pw):
                messages.error(request, "Current password is incorrect.")
            elif new_pw != confirm_pw:
                messages.error(request, "New passwords don't match.")
            elif len(new_pw) < 6:
                messages.error(request, "Password must be at least 6 characters.")
            else:
                user.set_password(new_pw)
                user.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Password changed successfully!")

        return redirect('account_settings')

    from django.shortcuts import render
    return render(request, 'students/account_settings.html', {'user': user})


@login_required
def notes_view(request):
    """Per-subject notes for revision."""
    from .models import StudentNote, Subject
    subjects = Subject.objects.filter(exam__student=request.user)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            subject_id = request.POST.get('subject')
            title = request.POST.get('title', '').strip()
            content = request.POST.get('content', '').strip()
            if subject_id and title and content:
                subject = Subject.objects.get(pk=subject_id, exam__student=request.user)
                StudentNote.objects.create(student=request.user, subject=subject, title=title, content=content)
                messages.success(request, "Note saved!")
        elif action == 'delete':
            note_id = request.POST.get('note_id')
            StudentNote.objects.filter(pk=note_id, student=request.user).delete()
            messages.success(request, "Note deleted.")
        return redirect('notes')

    notes = StudentNote.objects.filter(student=request.user).order_by('-updated_at')
    return render(request, 'students/notes.html', {'notes': notes, 'subjects': subjects})


@login_required
def calendar_view(request):
    """Calendar showing exams, study plan, and test dates."""
    import calendar as cal
    from .models import Test
    today = timezone.now().date()
    year = int(request.GET.get('year', today.year))
    month = int(request.GET.get('month', today.month))

    # Build calendar data
    cal_obj = cal.Calendar(firstweekday=0)
    weeks = cal_obj.monthdatescalendar(year, month)

    # Get events for this month
    exams = Exam.objects.filter(student=request.user, date__year=year, date__month=month)
    plans = StudyPlan.objects.filter(student=request.user, date__year=year, date__month=month)
    tests = Test.objects.filter(student=request.user, date__year=year, date__month=month)

    exam_dates = {e.date: e.name for e in exams}
    plan_dates = {}
    for p in plans:
        plan_dates.setdefault(p.date, []).append(p.subject.name)
    test_dates = {}
    for t in tests:
        d = t.date.date()
        test_dates.setdefault(d, []).append(t.subject.name if t.subject else 'Test')

    # Navigation
    if month == 1:
        prev_y, prev_m = year - 1, 12
    else:
        prev_y, prev_m = year, month - 1
    if month == 12:
        next_y, next_m = year + 1, 1
    else:
        next_y, next_m = year, month + 1

    month_name = cal.month_name[month]

    context = {
        'weeks': weeks, 'year': year, 'month': month, 'month_name': month_name,
        'today': today, 'exam_dates': exam_dates, 'plan_dates': plan_dates,
        'test_dates': test_dates,
        'prev_y': prev_y, 'prev_m': prev_m, 'next_y': next_y, 'next_m': next_m,
    }
    return render(request, 'students/calendar.html', context)


@login_required
def export_pdf(request):
    """Export study plans or test results as PDF."""
    from django.http import HttpResponse
    from .models import Test

    export_type = request.GET.get('type', 'plan')

    response = HttpResponse(content_type='text/html')
    response['Content-Disposition'] = f'attachment; filename="examplanner_{export_type}.html"'

    html = ['<html><head><style>']
    html.append('body{font-family:Arial,sans-serif;padding:20px;} ')
    html.append('h1{color:#6366F1;} table{width:100%;border-collapse:collapse;margin-top:15px;} ')
    html.append('th,td{border:1px solid #ddd;padding:8px;text-align:left;} ')
    html.append('th{background:#6366F1;color:#fff;} ')
    html.append('tr:nth-child(even){background:#f4f4ff;} ')
    html.append('.done{color:#10B981;font-weight:bold;} .pending{color:#EF4444;}')
    html.append('</style></head><body>')

    if export_type == 'plan':
        plans = StudyPlan.objects.filter(student=request.user).order_by('date')
        html.append(f'<h1>📋 Study Plan — {request.user.username}</h1>')
        html.append(f'<p>Generated on {timezone.now().strftime("%B %d, %Y")}</p>')
        html.append('<table><tr><th>Date</th><th>Subject</th><th>Topic</th><th>Hours</th><th>Status</th></tr>')
        for p in plans:
            status = '<span class="done">✅ Done</span>' if p.completed else '<span class="pending">⏳ Pending</span>'
            topic = p.topic or '—'
            html.append(f'<tr><td>{p.date}</td><td>{p.subject.name}</td><td>{topic}</td><td>{p.hours}h</td><td>{status}</td></tr>')
        html.append('</table>')

    elif export_type == 'results':
        tests = Test.objects.filter(student=request.user).order_by('-date')
        html.append(f'<h1>📊 Test Results — {request.user.username}</h1>')
        html.append(f'<p>Generated on {timezone.now().strftime("%B %d, %Y")}</p>')
        html.append('<table><tr><th>#</th><th>Subject</th><th>Date</th><th>Score</th><th>Total</th><th>%</th></tr>')
        for i, t in enumerate(tests, 1):
            pct = int((t.score / t.total_marks) * 100) if t.total_marks > 0 else 0
            subj = t.subject.name if t.subject else '—'
            html.append(f'<tr><td>{i}</td><td>{subj}</td><td>{t.date.strftime("%b %d, %Y")}</td><td>{t.score}</td><td>{t.total_marks}</td><td>{pct}%</td></tr>')
        html.append('</table>')

    html.append('</body></html>')
    response.write(''.join(html))
    return response
