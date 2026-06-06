from django.urls import path
from .views import (
    AdminDashboardView,
    StudentAnalyticsView,
    ChatHistoryView,
    FileUploadsView,
    MessagesView,
    MarkMessageReadView,
)

urlpatterns = [
    path('dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),
    path('students/', StudentAnalyticsView.as_view(), name='admin_students'),
    path('students/<int:pk>/', StudentAnalyticsView.as_view(), name='admin_student_detail'),
    path('chat-history/', ChatHistoryView.as_view(), name='admin_chat_history'),
    path('file-uploads/', FileUploadsView.as_view(), name='admin_file_uploads'),
    path('messages/', MessagesView.as_view(), name='admin_messages'),
    path('messages/<int:pk>/read/', MarkMessageReadView.as_view(), name='admin_mark_read'),
]
