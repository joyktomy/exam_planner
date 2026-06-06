from django.views.generic import ListView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from .models import ChatHistory, ExtractedTopic
from students.models import Subject, Exam
from django.conf import settings as django_settings
import json
import os
import time

def _build_system_context(user):
    """Build a rich context string about the student's subjects and topics."""
    lines = ["You are an AI Study Assistant for an exam preparation app called ExamPlanner."]
    lines.append("You help students prepare for exams by answering questions, explaining concepts,")
    lines.append("predicting likely exam questions, and analyzing uploaded images of notes/problems.")
    lines.append("")

    exams = Exam.objects.filter(student=user)
    if exams.exists():
        lines.append("The student is preparing for the following exams:")
        for exam in exams:
            lines.append(f"  Exam: {exam.name} (Date: {exam.date})")
            subjects = Subject.objects.filter(exam=exam)
            for subj in subjects:
                topics = ExtractedTopic.objects.filter(subject=subj).order_by('-frequency')[:15]
                topic_str = ", ".join([f"{t.name} (freq:{t.frequency})" for t in topics])
                lines.append(f"    Subject: {subj.name}")
                if topic_str:
                    lines.append(f"    Key Topics: {topic_str}")
        lines.append("")

    lines.append("RULES:")
    lines.append("- Be concise but thorough. Use bullet points and markdown formatting.")
    lines.append("- When predicting questions, base predictions on topic frequency and weightage.")
    lines.append("- When analyzing images, describe what you see and help explain the content.")
    lines.append("- Always relate answers to the student's specific subjects and exam context.")
    lines.append("- If asked to predict questions, generate 5-10 likely exam questions with answers.")

    return "\n".join(lines)


def _is_rate_limit_error(error):
    """Check if an exception is a rate-limit / quota error."""
    err = str(error).lower()
    return '429' in str(error) or 'quota' in err or 'resource_exhausted' in err or 'rate_limit' in err


def _ask_groq(user, message):
    """Send a message to Groq API (Llama 3.3 70B) and return the response."""
    api_key = getattr(django_settings, 'GROQ_API_KEY', '')
    if not api_key or api_key == 'YOUR_GROQ_API_KEY_HERE':
        return None  # Signal to try next provider

    try:
        from groq import Groq
        client = Groq(api_key=api_key)

        system_context = _build_system_context(user)

        # Build conversation history
        messages = [{"role": "system", "content": system_context}]
        recent = ChatHistory.objects.filter(user=user).order_by('-timestamp')[:6]
        for chat in reversed(list(recent)):
            messages.append({"role": "user", "content": chat.message})
            messages.append({"role": "assistant", "content": chat.response})
        messages.append({"role": "user", "content": message})

        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=messages,
            temperature=0.7,
            max_tokens=2048,
        )
        return response.choices[0].message.content

    except Exception as e:
        print(f"[AI Chat] Groq error: {type(e).__name__}: {e}")
        if _is_rate_limit_error(e):
            return None  # Try Gemini as fallback
        raise  # Re-raise non-rate-limit errors


def _ask_gemini(user, message, image_path=None):
    """Send a message to the Gemini API and return the response."""
    api_key = getattr(django_settings, 'GEMINI_API_KEY', '')
    if not api_key or api_key == 'YOUR_GEMINI_API_KEY_HERE':
        return None

    import google.generativeai as genai
    genai.configure(api_key=api_key)

    system_context = _build_system_context(user)

    recent = ChatHistory.objects.filter(user=user).order_by('-timestamp')[:6]
    history_parts = []
    for chat in reversed(list(recent)):
        history_parts.append({"role": "user", "parts": [chat.message]})
        history_parts.append({"role": "model", "parts": [chat.response]})

    model = genai.GenerativeModel(
        'gemini-2.0-flash',
        system_instruction=system_context
    )
    chat = model.start_chat(history=history_parts)

    if image_path and os.path.exists(image_path):
        import PIL.Image
        img = PIL.Image.open(image_path)
        response = chat.send_message([message, img])
    else:
        response = chat.send_message(message)

    return response.text


def _ask_ai(user, message, image_path=None):
    """Try Groq first (free, fast), then Gemini as fallback.
    Uses Gemini directly for image analysis.
    Retries up to 3 times with exponential backoff on rate-limit errors.
    """
    max_retries = 3
    backoff_seconds = 2

    for attempt in range(1, max_retries + 1):
        try:
            # For image analysis, use Gemini directly (Groq doesn't support images well)
            if image_path:
                result = _ask_gemini(user, message, image_path)
                if result:
                    return result

            # Try Groq first (faster, higher free-tier limit)
            result = _ask_groq(user, message)
            if result:
                return result

            # Fallback to Gemini for text
            result = _ask_gemini(user, message)
            if result:
                return result

            # No API keys configured at all
            return _fallback_response(user, message)

        except Exception as e:
            print(f"[AI Chat] Attempt {attempt}/{max_retries} failed: {type(e).__name__}: {e}")

            if _is_rate_limit_error(e) and attempt < max_retries:
                wait = backoff_seconds * (2 ** (attempt - 1))
                print(f"[AI Chat] Rate limited — retrying in {wait}s...")
                time.sleep(wait)
                continue

            if _is_rate_limit_error(e):
                return ("⏳ **Rate limit reached** — the AI service is temporarily busy.\n\n"
                        "Please wait **a minute** and try again.")
            return "⚠️ Something went wrong connecting to the AI. Please try again in a moment."


def _fallback_response(user, message):
    """Fallback when Gemini API is not available."""
    msg_lower = message.lower()

    topics = ExtractedTopic.objects.filter(subject__exam__student=user)
    found_topic = None
    for topic in topics:
        if topic.name.lower() in msg_lower:
            found_topic = topic
            break

    if found_topic:
        return (f"**{found_topic.name}** appears {found_topic.frequency} times in your syllabus "
                f"for **{found_topic.subject.name}**. It's a key concept you should focus on.\n\n"
                f"To get AI-powered detailed explanations, please set up your Gemini API key in settings.")

    if "predict" in msg_lower or "question" in msg_lower:
        subjects = Subject.objects.filter(exam__student=user)
        if subjects.exists():
            lines = ["Here are your subjects and top topics:\n"]
            for s in subjects:
                top_topics = ExtractedTopic.objects.filter(subject=s).order_by('-frequency')[:5]
                if top_topics:
                    names = ", ".join([t.name for t in top_topics])
                    lines.append(f"**{s.name}**: {names}")
            lines.append("\n*For AI-generated predicted questions, set up your Gemini API key.*")
            return "\n".join(lines)
        return "Upload your syllabus first so I can analyze the topics and predict questions."

    if "plan" in msg_lower:
        return "You can generate a study plan from the **Exam Detail** page. Click on your exam to get started!"

    if "test" in msg_lower:
        return "Take a daily test from the **Dashboard** — tests include AI-generated + previous year questions!"

    if "hello" in msg_lower or "hi" in msg_lower:
        return "Hello! 👋 I'm your **AI Study Assistant**. I can help you:\n- 📝 Predict exam questions\n- 📖 Explain concepts\n- 📷 Analyze images of notes\n- 📊 Study tips & strategies"

    return ("I'm your AI study assistant! Ask me to:\n"
            "- **Predict questions** for your subjects\n"
            "- **Explain** any topic from your syllabus\n"
            "- **Analyze** images of your notes or problems\n\n"
            "*For full AI capabilities, set up your Gemini API key.*")


class ChatView(LoginRequiredMixin, ListView):
    model = ChatHistory
    template_name = 'ai_engine/chat.html'
    context_object_name = 'chats'

    def get_queryset(self):
        return ChatHistory.objects.filter(user=self.request.user).order_by('timestamp')

    def post(self, request, *args, **kwargs):
        """Handle AJAX chat messages (text and image)."""
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

        # Clear chat
        if request.POST.get('clear_chat'):
            ChatHistory.objects.filter(user=request.user).delete()
            if is_ajax:
                return JsonResponse({'status': 'cleared'})
            return redirect('chat')

        message = request.POST.get('message', '').strip()
        image = request.FILES.get('image')

        if not message and not image:
            if is_ajax:
                return JsonResponse({'error': 'No message provided'}, status=400)
            return redirect('chat')

        if not message and image:
            message = "Please analyze this image and explain what you see."

        # Save image if uploaded
        image_path = None
        chat_type = 'text'
        chat_obj = ChatHistory(user=request.user, message=message, response='')

        if image:
            chat_obj.image = image
            chat_obj.chat_type = 'image'
            chat_type = 'image'
            chat_obj.save()  # Save first to get image path
            image_path = chat_obj.image.path
        else:
            chat_obj.save()

        # Get AI response
        response = _ask_ai(request.user, message, image_path)
        chat_obj.response = response
        chat_obj.save()

        if is_ajax:
            return JsonResponse({
                'message': message,
                'response': response,
                'chat_type': chat_type,
                'image_url': chat_obj.image.url if chat_obj.image else None,
                'timestamp': chat_obj.timestamp.strftime('%I:%M %p'),
            })

        return redirect('chat')
