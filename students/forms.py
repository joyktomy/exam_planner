from django import forms
from .models import Exam, Subject, SyllabusUpload, QuestionPaper


class ExamForm(forms.ModelForm):
    class Meta:
        model = Exam
        fields = ['name', 'date', 'schedule_mode', 'hours_per_day']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Final Semester Exams 2026'}),
            'date': forms.DateInput(attrs={'type': 'date'}),
            'schedule_mode': forms.Select(),
            'hours_per_day': forms.NumberInput(attrs={'min': 1, 'max': 16, 'step': 0.5, 'placeholder': '4'}),
        }
        labels = {
            'name': 'Exam Name',
            'date': 'Exam Date',
            'schedule_mode': 'Study Schedule Mode',
            'hours_per_day': 'Study Hours Per Day',
        }


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Mathematics'}),
        }


class SyllabusUploadForm(forms.ModelForm):
    class Meta:
        model = SyllabusUpload
        fields = ['file']
        widgets = {
            'file': forms.ClearableFileInput(attrs={'accept': '.pdf,.txt'}),
        }
        labels = {
            'file': 'Syllabus File (PDF or TXT)',
        }


class QuestionPaperForm(forms.ModelForm):
    class Meta:
        model = QuestionPaper
        fields = ['file', 'year']
        widgets = {
            'file': forms.ClearableFileInput(attrs={'accept': '*/*'}),
            'year': forms.NumberInput(attrs={'placeholder': 'e.g. 2024', 'min': 2000, 'max': 2030}),
        }
        labels = {
            'file': 'Question Paper',
            'year': 'Year',
        }
