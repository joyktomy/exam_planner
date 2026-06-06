from .models import StudentMessage


def unread_messages_count(request):
    if request.user.is_authenticated and request.user.is_staff:
        return {'unread_messages': StudentMessage.objects.filter(is_read=False).count()}
    return {'unread_messages': 0}
