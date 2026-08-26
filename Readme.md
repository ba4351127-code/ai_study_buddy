# AI Study Buddy (Streamlit + Groq)

An industry-quality Streamlit app powered by the Groq API that helps students study smarter, not harder. Features multi-user support, adaptive quizzing, gamified Kahoot-style play, and more.

## Features

- **Explain** — get your notes or any topic explained at a level you choose (Like I'm 10 / High school / University)
- **Adaptive Quiz** — generates 5 questions that weight topics you've struggled with from past quizzes; explains the specific misconception behind each wrong answer
- **Kahoot-style mode** — one question at a time, 20-second countdown, speed-based scoring
- **Revision plan** — a day-by-day study plan that emphasises your weak topics
- **Doubt chat** — a chatbot with Socratic mode that guides you to the answer instead of just giving it
- **Flashcards** — flip-through card deck generated from your notes
- **Feynman mode** — explain a concept in your own words; the AI scores your understanding and flags gaps
- **Concept map** — interactive draggable node diagram of how your notes' ideas connect
- **Progress dashboard** — study streak, quiz score history chart, and topics to review
- **Key topics (local ML)** — TF-IDF keyword extraction with no API call

Notes can be pasted directly or uploaded as a PDF, DOCX, or TXT file.

---

## Setup

### 1. Clone the repo and install dependencies

```bash
git clone <your-repo-url>
cd AI_Buddy
pip install -r requirements.txt
```

### 2. Create your `.env` file

```bash
cp .env.example .env
```

Then edit `.env` and fill in both values:

```
GROQ_API_KEY=your_actual_groq_key_here
DATABASE_URL=postgresql://user:password@localhost:5432/study_buddy
```

**Get a free Groq API key:** https://console.groq.com → sign up → API Keys → Create key

`.env` is already in `.gitignore` — it will never be committed.

### 3. Set up PostgreSQL

You need a running PostgreSQL instance. Options:

**Local (recommended for development):**
```bash
# macOS (Homebrew)
brew install postgresql && brew services start postgresql
createdb study_buddy

# Ubuntu/Debian
sudo apt install postgresql
sudo -u postgres createdb study_buddy
```

**Free cloud (recommended for demos/deployment):**
- [Supabase](https://supabase.com) — free tier, get connection string from Settings → Database
- [Neon](https://neon.tech) — free tier, get connection string from the dashboard

### 4. Run the database schema

```bash
psql $DATABASE_URL < schema.sql
```

Or using your full connection string:

```bash
psql postgresql://user:password@localhost:5432/study_buddy < schema.sql
```

### 5. Run the app

```bash
streamlit run app.py
```

Open `http://localhost:8501` in your browser.

### 6. Enter your username

On first load, enter any name to start your session. Your quiz scores, streaks, and progress are saved under that name — use the same name each time to keep your history. Use the **Switch user** button in the sidebar to change users.

---

## Files

| File | Purpose |
|------|---------|
| `app.py` | Streamlit UI — all tab logic and session management |
| `utils.py` | Groq API calls (with retry), input sanitisation, JSON parse safety, file extraction, TF-IDF |
| `db.py` | PostgreSQL data layer via SQLAlchemy — quiz history, weak topics, streaks |
| `schema.sql` | PostgreSQL table definitions — run once to initialise the database |
| `requirements.txt` | Pinned Python dependencies |
| `.env.example` | Template for your `.env` file — copy and fill in before running |

---

## Security notes

- **Never hardcode your API key in `app.py`.** The app loads it from `.env` automatically. The sidebar input is a session-only fallback for quick demos.
- User data is isolated by username — each user only sees their own quiz history and streak.
- All user-supplied text is sanitised (null bytes stripped, length capped at 12,000 chars) before being sent to the LLM.

---

## Demo tips (hackathon video)

Features most worth showing on camera, in order of impact:

1. **Username login** — show two different names producing separate progress dashboards
2. **Concept map** — paste a chunk of notes, hit generate, drag the nodes around live
3. **Kahoot-style quiz** — answer live; show the countdown timer and speed-based score jumping
4. **Feynman mode** — type a rough explanation, show the AI catching the specific gap or misconception
5. **Misconception-aware quiz feedback** — deliberately pick a wrong answer; show it explains *why* that choice is tempting
6. **Socratic chat** — ask a question in Socratic mode; show it guiding rather than answering directly

---

## Notes

- To change the LLM model, edit `MODEL` in `utils.py`. Valid Groq models as of 2025: `llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `mixtral-8x7b-32768`. Check [console.groq.com/docs/models](https://console.groq.com/docs/models) if you hit a `model_not_found` error.
- The app retries Groq API calls up to 3 times with exponential backoff on rate-limit and transient errors.
- Progress data lives in your PostgreSQL database. Delete and recreate the tables to reset all data.
- **IBM Bob** is IBM's IDE-integrated AI coding assistant — if your hackathon provisioned you a Bob account, "meaningful use of Bob" means using it while building this project, not wiring it into `app.py`.
