from django.db import models
from django.conf import settings
from students.models import Subject

class ExtractedTopic(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='topics')
    name = models.CharField(max_length=200)
    frequency = models.IntegerField(default=1)
    weightage = models.FloatField(default=0.0) # Calculated importance
    source_file = models.CharField(max_length=255, blank=True) # PDF filename

    def __str__(self):
        return f"{self.name} ({self.frequency})"

class ChatHistory(models.Model):
    CHAT_TYPE_CHOICES = (
        ('text', 'Text'),
        ('image', 'Image'),
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    message = models.TextField()
    response = models.TextField()
    image = models.ImageField(upload_to='chat_images/', blank=True, null=True)
    chat_type = models.CharField(max_length=10, choices=CHAT_TYPE_CHOICES, default='text')
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Chat by {self.user.username} at {self.timestamp}"
