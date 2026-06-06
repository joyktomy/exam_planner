import PyPDF2
import spacy
import re
import json
import random
from collections import Counter
from datetime import timedelta, date, datetime
from django.conf import settings as django_settings
from students.models import Subject, StudyPlan, SyllabusUpload, QuestionPaper
from ai_engine.models import ExtractedTopic

# Load spaCy model
try:
    nlp = spacy.load("en_core_web_sm")
except OSError:
    import subprocess
    subprocess.run(["python", "-m", "spacy", "download", "en_core_web_sm"])
    nlp = spacy.load("en_core_web_sm")

def extract_text_from_pdf(pdf_file_path):
    """
    Extract text from a PDF or .txt file.
    Uses pdfplumber (handles tables in university-format PDFs) with PyPDF2 as fallback.
    Also handles plain .txt files directly.
    """
    path = str(pdf_file_path)

    # ── Handle plain text files ──
    if path.lower().endswith('.txt'):
        try:
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                return f.read()
        except Exception as e:
            print(f"Error reading TXT: {e}")
            return ""

    # ── Try pdfplumber first (better table support) ──
    try:
        import pdfplumber
        text_parts = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                # Extract tables row-by-row so cells don't get lost
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        row_text = '  '.join(
                            cell.strip() for cell in row if cell and cell.strip()
                        )
                        if row_text:
                            text_parts.append(row_text)
                # Also get regular paragraph text
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
        result = '\n'.join(text_parts)
        if result.strip():
            return result
    except Exception as e:
        print(f"pdfplumber failed ({e}), falling back to PyPDF2")

    # ── Fallback: PyPDF2 ──
    try:
        reader = PyPDF2.PdfReader(path)
        text = ""
        for page in reader.pages:
            text += (page.extract_text() or "") + "\n"
        return text
    except Exception as e:
        print(f"Error reading PDF: {e}")
        return ""


def analyze_and_store_topics(text, subject_obj):
    """
    Extract structured syllabus topics from PDF text.
    Skips front-matter (cover page, acknowledgement, TOC) by finding
    the first Unit/Module heading, then extracts numbered/bulleted items.
    """
    if not text:
        return

    import re as _re

    # Clear old topics
    ExtractedTopic.objects.filter(subject=subject_obj).delete()

    lines = [l.strip() for l in text.split('\n') if l.strip()]

    # ── Phase 1: Find where real syllabus content starts ──
    # Look for the first "Unit N" or "Module N" heading
    _UNIT_START = _re.compile(
        r'^(?:unit|module|chapter)\s*[\d]+', _re.IGNORECASE
    )
    start_idx = 0
    for i, line in enumerate(lines):
        if _UNIT_START.match(line):
            start_idx = i
            break

    # Use only lines from the first Unit heading onward
    content_lines = lines[start_idx:]
    # If no Unit heading found, use all lines (fallback for short docs)
    if start_idx == 0:
        content_lines = lines

    # ── Phase 2: Extract topic names ──
    patterns = [
        # "Unit 1: Introduction to Android" / "Module 2 - Java"
        _re.compile(r'(?i)^(?:unit|module|chapter|topic|section)\s*[\d]+\s*[:-]?\s*(.{4,90})'),
        # "1. Introduction" / "1) Android Versions"
        _re.compile(r'^\d{1,2}[.)\]]\s+(.{3,90})'),
        # "1.1 Android Activity"
        _re.compile(r'^\d+\.\d+[.\s]+(.{3,90})'),
        # bullet: "- JDK" / "* SQLite"
        _re.compile(r'^[*\-\u2022\u2023\u25e6]\s+(.{3,90})'),
        # Plain topic line: "Android SDK", "Shared Preferences"
        _re.compile(r'^([A-Za-z][A-Za-z0-9 ()/+.]{1,55}[A-Za-z0-9)])$'),
        # Short acronym: "JDK", "JSON", "SDK"
        _re.compile(r'^([A-Za-z]{2,20})$'),
    ]

    # Broad junk filter catching university doc boilerplate
    _JUNK = _re.compile(
        r'(?:'
        r'university|faculty|board of studies|prepared by|page no|'
        r'acknowledgement|registrar|syndicate|academic council|dean|principal|'
        r'programme objective|course design|duration of course|sem title|'
        r'complementary|vocational|credit|scheme|'
        r'(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+)\s*semester|'
        r'(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4}|'
        r'\b\d{4}\b|'  # bare years like 2017, 2020
        r'^(?:scope|introduction|model|design|foreword)$'
        r')',
        _re.IGNORECASE
    )
    _Q_WORD = _re.compile(
        r'^(explain|describe|write|list|what|how|why|define|state|compare|'
        r'differentiate|distinguish|illustrate|demonstrate|show|discuss|find|'
        r'calculate|mention|evaluate|outline|examine|analyse|analyze|prove|'
        r'draw|derive|enlist|name|give|identify)',
        _re.IGNORECASE
    )

    topics = []
    seen = set()

    for line in content_lines:
        if len(line) < 4 or len(line) > 120:
            continue
        for pat in patterns:
            m = pat.match(line)
            if m:
                groups = [g for g in m.groups() if g]
                name = groups[-1].strip() if groups else line
                name = _re.sub(r'[\s\.,\;\:]+$', '', name).strip()
                if len(name) < 4:
                    continue
                if _re.match(r'^[\d\s\.,]+$', name):
                    continue  # page numbers / marks
                if _JUNK.search(name):
                    continue
                if name.endswith('?') or _Q_WORD.match(name):
                    continue  # question lines go to QP section
                norm = name.lower()
                if norm not in seen:
                    seen.add(norm)
                    topics.append(name)
                break

    # ── Fallback: noun frequency if too few structured topics found ──
    if len(topics) < 5:
        doc = nlp(text[:50000])
        words = [
            token.text.lower()
            for token in doc
            if token.pos_ in ['NOUN', 'PROPN']
            and not token.is_stop
            and not token.is_punct
            and len(token.text) > 3
        ]
        word_freq = Counter(words)
        for word, freq in word_freq.most_common(30):
            cap = word.capitalize()
            if cap.lower() not in seen and not _JUNK.search(cap):
                seen.add(cap.lower())
                topics.append(cap)

    # ── Save — first topics in the syllabus get higher weightage ──
    total = len(topics)
    for i, name in enumerate(topics[:40]):
        ExtractedTopic.objects.create(
            subject=subject_obj,
            name=name,
            frequency=1,
            weightage=float(total - i),
        )



def _get_difficulty_scores(subjects):
    """Calculate difficulty score per subject based on topic frequency/weightage."""
    scores = {}
    for subj in subjects:
        topics = ExtractedTopic.objects.filter(subject=subj)
        # More topics with higher weightage = more complex subject
        if topics.exists():
            avg_weight = sum(t.weightage for t in topics) / topics.count()
            topic_count = topics.count()
            scores[subj.pk] = avg_weight * 0.5 + topic_count * 2.0
        else:
            scores[subj.pk] = 5.0  # Default mid-difficulty
    return scores


def generate_study_plan_logic(student, exam_obj):
    """Generate a study plan based on the exam's schedule_mode."""
    subjects = list(exam_obj.subjects.all())
    if not subjects:
        return False
    
    today = date.today()
    days_remaining = (exam_obj.date - today).days
    
    if days_remaining <= 0:
        return False

    # Clear future uncompleted plans to regenerate
    StudyPlan.objects.filter(student=student, date__gte=today, completed=False).delete()
    
    hours_per_day = exam_obj.hours_per_day or 4.0
    mode = exam_obj.schedule_mode or 'time'
    
    # Get difficulty scores
    difficulty = _get_difficulty_scores(subjects)
    
    if mode == 'time':
        _generate_time_based(student, subjects, today, days_remaining, hours_per_day)
    elif mode == 'difficulty':
        _generate_difficulty_based(student, subjects, today, days_remaining, hours_per_day, difficulty)
    elif mode == 'both':
        _generate_combined(student, subjects, today, days_remaining, hours_per_day, difficulty)
    else:
        _generate_time_based(student, subjects, today, days_remaining, hours_per_day)
    
    return True


def _get_topic_for_day(subject, day_offset):
    """Get a topic for a given day, cycling through available topics."""
    topics = ExtractedTopic.objects.filter(subject=subject).order_by('-weightage')
    if topics.exists():
        topic_obj = topics[day_offset % topics.count()]
        return topic_obj.name
    return "General Study"


def _generate_time_based(student, subjects, today, days_remaining, hours_per_day):
    """
    Time Based: Distribute hours equally across all subjects.
    Each day covers one subject in round-robin order.
    """
    for day_offset in range(days_remaining):
        study_date = today + timedelta(days=day_offset)
        subject = subjects[day_offset % len(subjects)]
        
        is_revision = (day_offset > 0 and day_offset % 6 == 0)
        topic = "Weekly Revision" if is_revision else _get_topic_for_day(subject, day_offset)
        
        StudyPlan.objects.create(
            student=student,
            date=study_date,
            subject=subject,
            hours=hours_per_day,
            topic=topic,
            revision=is_revision
        )


def _generate_difficulty_based(student, subjects, today, days_remaining, hours_per_day, difficulty):
    """
    Difficulty Based: Harder subjects get more study days.
    Subjects are sorted by difficulty (hardest first) and get proportionally more time.
    """
    total_difficulty = sum(difficulty.values()) or 1
    
    # Calculate proportional days per subject
    subject_days = {}
    remaining_days = days_remaining
    sorted_subjects = sorted(subjects, key=lambda s: difficulty.get(s.pk, 5), reverse=True)
    
    for i, subj in enumerate(sorted_subjects):
        if i == len(sorted_subjects) - 1:
            subject_days[subj.pk] = remaining_days
        else:
            ratio = difficulty.get(subj.pk, 5) / total_difficulty
            days_for_subject = max(1, int(days_remaining * ratio))
            subject_days[subj.pk] = days_for_subject
            remaining_days -= days_for_subject
    
    # Build the schedule: toughest subjects first, then easier ones
    day_offset = 0
    for subj in sorted_subjects:
        n_days = subject_days.get(subj.pk, 1)
        for d in range(n_days):
            if day_offset >= days_remaining:
                break
            study_date = today + timedelta(days=day_offset)
            is_revision = (d > 0 and d % 5 == 0)
            topic = "Revision" if is_revision else _get_topic_for_day(subj, d)
            
            StudyPlan.objects.create(
                student=student,
                date=study_date,
                subject=subj,
                hours=hours_per_day,
                topic=topic,
                revision=is_revision
            )
            day_offset += 1


def _generate_combined(student, subjects, today, days_remaining, hours_per_day, difficulty):
    """
    Combined: Interleave subjects but allocate more hours to harder subjects.
    Uses round-robin rotation but adjusts study hours per subject by difficulty.
    """
    total_difficulty = sum(difficulty.values()) or 1
    
    # Calculate hours multiplier per subject
    avg_difficulty = total_difficulty / len(subjects)
    
    for day_offset in range(days_remaining):
        study_date = today + timedelta(days=day_offset)
        subject = subjects[day_offset % len(subjects)]
        
        # Adjust hours: harder subjects get more time
        subj_difficulty = difficulty.get(subject.pk, avg_difficulty)
        ratio = subj_difficulty / avg_difficulty
        adjusted_hours = round(hours_per_day * min(ratio, 1.5), 1)  # Cap at 1.5x
        
        is_revision = (day_offset > 0 and day_offset % 6 == 0)
        topic = "Weekly Revision" if is_revision else _get_topic_for_day(subject, day_offset)
        
        StudyPlan.objects.create(
            student=student,
            date=study_date,
            subject=subject,
            hours=adjusted_hours,
            topic=topic,
            revision=is_revision
        )


def parse_timetable_pdf(exam_obj):
    """
    Parse an uploaded timetable PDF to extract subjects and dates.
    Creates Subject records and updates the exam date to the last exam date found.
    Returns (subjects_created, last_date) or ([], None) on failure.
    """
    if not exam_obj.timetable:
        return [], None

    text = extract_text_from_pdf(exam_obj.timetable)
    if not text:
        return [], None

    # Common date patterns found in timetables
    date_patterns = [
        r'(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})',       # DD/MM/YYYY or DD-MM-YYYY
        r'(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+(\d{2,4})',  # 15 March 2026
        r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+(\d{1,2}),?\s+(\d{2,4})',  # March 15, 2026
    ]

    lines = text.split('\n')
    subjects_created = []
    last_date = None

    for line in lines:
        line = line.strip()
        if not line or len(line) < 5:
            continue

        # Try to find a date in this line
        found_date = None
        for i, pattern in enumerate(date_patterns):
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                try:
                    groups = match.groups()
                    if i == 0:
                        d, m, y = int(groups[0]), int(groups[1]), int(groups[2])
                        if y < 100:
                            y += 2000
                        found_date = date(y, m, d)
                    elif i == 1:
                        d = int(groups[0])
                        m = datetime.strptime(groups[1][:3], '%b').month
                        y = int(groups[2])
                        if y < 100:
                            y += 2000
                        found_date = date(y, m, d)
                    elif i == 2:
                        m = datetime.strptime(groups[0][:3], '%b').month
                        d = int(groups[1])
                        y = int(groups[2])
                        if y < 100:
                            y += 2000
                        found_date = date(y, m, d)
                except (ValueError, IndexError):
                    continue
                break

        if found_date:
            # Extract subject name: remove the date part and clean up
            subject_text = re.sub(r'\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}', '', line)
            subject_text = re.sub(r'\d{1,2}\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+\d{2,4}', '', subject_text, flags=re.IGNORECASE)
            subject_text = re.sub(r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+\d{1,2},?\s+\d{2,4}', '', subject_text, flags=re.IGNORECASE)

            # Clean common timetable words
            subject_text = re.sub(r'(paper|code|slot|session|morning|afternoon|evening|exam|time|date|day|sr\.?\s*no\.?|s\.?no\.?|roll)', '', subject_text, flags=re.IGNORECASE)
            subject_text = re.sub(r'[\d:.\-|/]+', ' ', subject_text)
            subject_text = re.sub(r'\s+', ' ', subject_text).strip()

            # Only create if we have a meaningful subject name
            if subject_text and len(subject_text) > 2:
                subject_name = subject_text.title()[:200]
                subj, created = Subject.objects.get_or_create(
                    exam=exam_obj,
                    name=subject_name
                )
                if created:
                    subjects_created.append(subj)
                last_date = found_date

    # Update exam date to the last exam date found
    if last_date and last_date > date.today():
        exam_obj.date = last_date
        exam_obj.save()

    return subjects_created, last_date


def _get_subject_context(subject):
    """Gather syllabus + question paper text for a subject."""
    context_parts = []

    # Syllabus text
    for syl in SyllabusUpload.objects.filter(subject=subject):
        try:
            text = extract_text_from_pdf(syl.file)
            if text:
                context_parts.append(f"SYLLABUS:\n{text[:3000]}")
        except Exception:
            pass

    # Question paper text
    for qp in QuestionPaper.objects.filter(subject=subject):
        try:
            text = extract_text_from_pdf(qp.file)
            if text:
                context_parts.append(f"QUESTION PAPER:\n{text[:3000]}")
        except Exception:
            pass

    # Topics
    topics = ExtractedTopic.objects.filter(subject=subject)
    if topics.exists():
        topic_names = ', '.join(t.name for t in topics[:20])
        context_parts.append(f"KEY TOPICS: {topic_names}")

    return '\n\n'.join(context_parts)


def generate_ai_questions(subject):
    """
    Use Groq (primary) or Gemini (fallback) API to generate a structured 3-part MCQ test.
    Part A: 3 questions x 3 marks
    Part B: 3 questions x 7 marks
    Part C: 1 question x 20 marks
    Total: 7 questions, 50 marks

    Returns list of dicts with keys: part, marks, question, A, B, C, D, answer
    Falls back to template questions if API fails.
    """
    context = _get_subject_context(subject)
    if not context:
        context = f"Subject: {subject.name}"

    prompt = f"""You are an exam question generator for the subject: {subject.name}.

Based on the following study material AND previous year question papers, generate a structured MCQ test paper.

{context}

IMPORTANT RULES:
1. If QUESTION PAPER content is provided above, you MUST include questions directly adapted from those papers (mark them with "source":"previous_year").
2. Fill remaining slots with new AI-generated questions based on the syllabus (mark them with "source":"ai_generated").
3. Try to include as many previous year questions as possible. Convert any non-MCQ questions from papers into MCQ format.

Generate EXACTLY this structure as a JSON array:
- Part A: 3 questions, each worth 3 marks (basic/recall level)
- Part B: 3 questions, each worth 7 marks (application/understanding level)
- Part C: 1 question, worth 20 marks (analysis/evaluation level)

Each question must have 4 options (A, B, C, D) with exactly ONE correct answer.
Randomize which option is correct (don't always make A correct).

Return ONLY valid JSON array, no markdown, no explanation:
[
  {{"part":"A","marks":3,"source":"previous_year","question":"...","A":"...","B":"...","C":"...","D":"...","answer":"B"}},
  {{"part":"A","marks":3,"source":"ai_generated","question":"...","A":"...","B":"...","C":"...","D":"...","answer":"A"}},
  {{"part":"A","marks":3,"source":"previous_year","question":"...","A":"...","B":"...","C":"...","D":"...","answer":"D"}},
  {{"part":"B","marks":7,"source":"ai_generated","question":"...","A":"...","B":"...","C":"...","D":"...","answer":"C"}},
  {{"part":"B","marks":7,"source":"previous_year","question":"...","A":"...","B":"...","C":"...","D":"...","answer":"A"}},
  {{"part":"B","marks":7,"source":"ai_generated","question":"...","A":"...","B":"...","C":"...","D":"...","answer":"B"}},
  {{"part":"C","marks":20,"source":"previous_year","question":"...","A":"...","B":"...","C":"...","D":"...","answer":"D"}}
]"""

    # Try Groq first (faster, higher free-tier limit)
    groq_key = getattr(django_settings, 'GROQ_API_KEY', '')
    if groq_key and groq_key != 'YOUR_GROQ_API_KEY_HERE':
        try:
            from groq import Groq
            client = Groq(api_key=groq_key)
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,
                max_tokens=3000,
            )
            text = response.choices[0].message.content.strip()
            questions = _parse_ai_questions(text, subject)
            if questions:
                return questions
            print("[Test Gen] Groq response failed validation, trying Gemini...")
        except Exception as e:
            print(f"[Test Gen] Groq error: {e}, trying Gemini...")

    # Fallback to Gemini
    gemini_key = getattr(django_settings, 'GEMINI_API_KEY', '')
    if gemini_key and gemini_key != 'YOUR_GEMINI_API_KEY_HERE':
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel('gemini-2.0-flash')
            response = model.generate_content(prompt)
            text = response.text.strip()
            questions = _parse_ai_questions(text, subject)
            if questions:
                return questions
            print("[Test Gen] Gemini response failed validation")
        except Exception as e:
            print(f"[Test Gen] Gemini error: {e}")

    return _fallback_questions(subject)


def _parse_ai_questions(text, subject):
    """Parse and validate AI-generated question JSON. Returns list or None."""
    # Clean markdown code blocks if present
    if text.startswith('```'):
        text = re.sub(r'^```\w*\n?', '', text)
        text = re.sub(r'\n?```$', '', text)
        text = text.strip()

    try:
        questions = json.loads(text)
    except json.JSONDecodeError:
        print(f"[Test Gen] Invalid JSON from AI")
        return None

    if not isinstance(questions, list) or len(questions) != 7:
        print(f"[Test Gen] AI returned {len(questions) if isinstance(questions, list) else 'non-list'} items")
        return None

    for q in questions:
        required = ['part', 'marks', 'question', 'A', 'B', 'C', 'D', 'answer']
        if not all(k in q for k in required):
            print(f"[Test Gen] AI question missing keys: {q.keys()}")
            return None
        if q['answer'] not in ['A', 'B', 'C', 'D']:
            q['answer'] = 'A'

    return questions


def _fallback_questions(subject):
    """Generate template questions when AI is unavailable."""
    topics = list(ExtractedTopic.objects.filter(subject=subject)[:10])
    questions = []
    options = ['A', 'B', 'C', 'D']

    # Part A: 3 basic questions
    for i in range(3):
        topic = topics[i].name if i < len(topics) else subject.name
        correct = random.choice(options)
        questions.append({
            'part': 'A', 'marks': 3, 'source': 'ai_generated',
            'question': f"Which of the following best describes '{topic}' in {subject.name}?",
            'A': f"{topic} is a fundamental concept in {subject.name}",
            'B': f"{topic} is unrelated to {subject.name}",
            'C': f"{topic} is only used in advanced applications",
            'D': f"{topic} has been deprecated in modern practice",
            'answer': 'A'
        })

    # Part B: 3 application questions
    for i in range(3):
        idx = i + 3
        topic = topics[idx].name if idx < len(topics) else subject.name
        questions.append({
            'part': 'B', 'marks': 7, 'source': 'ai_generated',
            'question': f"How is '{topic}' applied in real-world {subject.name} scenarios?",
            'A': f"It is used for theoretical analysis only",
            'B': f"It forms the basis for practical implementations in {subject.name}",
            'C': f"It has no practical applications",
            'D': f"It is only relevant in historical contexts",
            'answer': 'B'
        })

    # Part C: 1 comprehensive question
    topic = topics[6].name if len(topics) > 6 else subject.name
    questions.append({
        'part': 'C', 'marks': 20, 'source': 'ai_generated',
        'question': f"Considering the overall scope of {subject.name}, which statement best evaluates the role of '{topic}'?",
        'A': f"It is a minor topic with limited significance",
        'B': f"It is only important for beginners",
        'C': f"It is a critical concept that underpins core principles in {subject.name}",
        'D': f"It is primarily used in unrelated fields",
        'answer': 'C'
    })

    return questions
