# 🎓 Exam Planner

> An AI-powered exam preparation platform built with **Django** and **PostgreSQL**, featuring a student dashboard, AI study planning, PDF analysis, and an admin analytics panel.

---

## ✨ Features

| Module | Description |
|---|---|
| 📋 **Student Dashboard** | Manage exams, upload syllabi, track study progress |
| 🤖 **AI Study Planner** | Auto-generate personalised study plans using Gemini & Groq AI |
| 📄 **PDF Analyser** | Extract content from uploaded PDFs using PyMuPDF / pdfplumber |
| ❓ **Question Generator** | AI-generated practice questions from study material |
| 🛡️ **Admin Panel** | Analytics, user management, messaging, and reporting |
| 🔐 **Custom Auth** | Role-based login system (Student / Admin) |

---

## 🛠️ Tech Stack

- **Backend**: Django 6.0.2, Python 3.x  
- **Database**: PostgreSQL  
- **AI**: Google Gemini API, Groq API, spaCy NLP  
- **PDF Processing**: PyMuPDF, pdfplumber, PyPDF2  
- **ML**: scikit-learn, numpy, scipy  
- **Frontend**: HTML, CSS, JavaScript (Django Templates)

---

## ⚙️ Prerequisites

Make sure you have these installed before starting:

- ✅ [Python 3.10+](https://www.python.org/downloads/)
- ✅ [PostgreSQL 14+](https://www.postgresql.org/download/)
- ✅ [Git](https://git-scm.com/downloads)
- ✅ [pip](https://pip.pypa.io/en/stable/)

---

## 🚀 Setup Guide (Step by Step)

### Step 1 — Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/exam_planner.git
cd exam_planner
```

---

### Step 2 — Create & Activate a Virtual Environment

**Windows:**
```bash
python -m venv venv
venv\Scripts\activate
```

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

You should see `(venv)` in your terminal prompt.

---

### Step 3 — Install Dependencies

```bash
pip install -r requirements.txt
```

> **Note:** `spacy` language model also needs to be downloaded:
> ```bash
> python -m spacy download en_core_web_sm
> ```

---

### Step 4 — Set Up PostgreSQL Database

1. Open **pgAdmin** or the **psql** terminal.
2. Create a new database:

```sql
CREATE DATABASE exam_planner_db;
```

3. Make sure your PostgreSQL user (default: `postgres`) has access to it.

---

### Step 5 — Configure Environment Variables

1. Copy the example environment file:

```bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

2. Open `.env` in any text editor and fill in your values:

```env
SECRET_KEY=your-django-secret-key
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=exam_planner_db
DB_USER=postgres
DB_PASSWORD=your_postgres_password
DB_HOST=localhost
DB_PORT=5432

GEMINI_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key
```

> 🔑 **Get your free API keys:**
> - Gemini: https://aistudio.google.com/apikey
> - Groq: https://console.groq.com/keys

---

### Step 6 — Run Database Migrations

```bash
python manage.py makemigrations
python manage.py migrate
```

---

### Step 7 — Create a Superuser (Admin Account)

```bash
python manage.py createsuperuser
```

Follow the prompts to set a username, email, and password.

---

### Step 8 — Collect Static Files

```bash
python manage.py collectstatic
```

---

### Step 9 — Start the Development Server

```bash
python manage.py runserver
```

Open your browser and go to: **http://127.0.0.1:8000**

Admin panel: **http://127.0.0.1:8000/admin**

---

## 📁 Project Structure

```
exam_planner/
├── accounts/           # Custom user model & authentication
├── adminpanel/         # Admin dashboard, analytics, messaging
├── ai_engine/          # AI study planner & question generator
├── students/           # Student dashboard, exam management
├── exam_planner/       # Django project settings & URLs
├── templates/          # HTML templates
├── static/             # CSS, JS, images
├── media/              # User-uploaded files (not in Git)
├── requirements.txt    # Python dependencies
├── .env.example        # Environment variable template
└── manage.py           # Django management script
```

---

## 🔒 Security Notes

- The `.env` file contains your real secrets — it is **excluded from Git** via `.gitignore`
- Never share or commit your actual API keys or database passwords
- Change `DEBUG=False` and set a strong `SECRET_KEY` before deploying to production

---

## 🤝 Contributing

1. Fork this repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Commit changes: `git commit -m "Add your feature"`
4. Push to branch: `git push origin feature/your-feature`
5. Open a Pull Request

---

## 📄 License

This project is for academic purposes.

---

*Built with ❤️ using Django + AI*
