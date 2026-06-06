from django.urls import path
from .views import (
    HomePageView, StudentDashboardView, ExamCreateView, ExamDetailView,
    add_subject, upload_syllabus, upload_question_paper, generate_plan,
    toggle_task, send_message, upload_timetable, account_settings,
    notes_view, calendar_view, export_pdf, delete_exam, reanalyze_subject
)
from .test_views import start_daily_test, start_subject_test, DailyTestView, TestResultsView, progress_view, start_today_test


urlpatterns = [
    path('', HomePageView.as_view(), name='home'),
    path('dashboard/', StudentDashboardView.as_view(), name='dashboard'),
    path('exam/new/', ExamCreateView.as_view(), name='exam_create'),
    path('exam/<int:pk>/', ExamDetailView.as_view(), name='exam_detail'),
    path('exam/<int:pk>/add_subject/', add_subject, name='add_subject'),
    path('exam/<int:pk>/upload_timetable/', upload_timetable, name='upload_timetable'),
    path('exam/<int:pk>/delete/', delete_exam, name='delete_exam'),
    path('subject/<int:subject_pk>/upload/', upload_syllabus, name='upload_syllabus'),
    path('subject/<int:subject_pk>/upload_qp/', upload_question_paper, name='upload_question_paper'),
    path('exam/<int:pk>/generate_plan/', generate_plan, name='generate_plan'),
    path('subject/<int:pk>/reanalyze/', reanalyze_subject, name='reanalyze_subject'),

    path('task/<int:plan_pk>/toggle/', toggle_task, name='toggle_task'),
    path('test/start/', start_daily_test, name='start_test'),
    path('test/today/', start_today_test, name='start_today_test'),
    path('test/<int:pk>/', DailyTestView.as_view(), name='take_test'),
    path('test/<int:pk>/results/', TestResultsView.as_view(), name='test_results'),
    path('test/subject/<int:subject_pk>/', start_subject_test, name='start_subject_test'),
    path('progress/', progress_view, name='progress'),
    path('notes/', notes_view, name='notes'),
    path('calendar/', calendar_view, name='calendar'),
    path('export/', export_pdf, name='export_pdf'),
    path('settings/', account_settings, name='account_settings'),
    path('terms/', HomePageView.as_view(template_name='students/terms.html'), name='terms'),
    path('privacy/', HomePageView.as_view(template_name='students/privacy.html'), name='privacy'),
    path('message/send/', send_message, name='send_message'),
]

