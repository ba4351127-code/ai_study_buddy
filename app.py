import json
import logging
import os
import time

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from streamlit_agraph import agraph, Node, Edge, Config
from streamlit_autorefresh import st_autorefresh

import db
from utils import MODEL, ask, extract_keywords, extract_text_from_file, sanitise_input, safe_json_parse

load_dotenv()

logging.basicConfig(level=logging.INFO)

st.set_page_config(page_title="AI Study Buddy", page_icon="📘", layout="centered")

engine = db.get_connection()

KAHOOT_TIME_LIMIT = 20  # seconds per question
KAHOOT_MAX_POINTS = 1000
KAHOOT_MIN_POINTS = 200
OPTION_STYLES = [
    ("🔺", "#E21B3C"),  # red triangle
    ("🔷", "#1368CE"),  # blue diamond
    ("🟡", "#D89E00"),  # yellow circle
    ("🟩", "#26890C"),  # green square
]

# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
for key, default in {
    "username": "",
    "chat": [],
    "quiz": None,
    "quiz_answers": {},
    "quiz_checked": False,
    "fc_cards": None,
    "fc_index": 0,
    "fc_revealed": False,
    "concept_map": None,
    "notes_text": "",
    "last_uploaded_name": None,
    "kahoot_index": 0,
    "kahoot_score": 0,
    "kahoot_answered": False,
    "kahoot_start_time": None,
    "kahoot_last_result": None,
    "kahoot_finished": False,
    "kahoot_results": [],
}.items():
    if key not in st.session_state:
        st.session_state[key] = default


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Setup")
    st.session_state["api_key"] = st.text_input(
        "Groq API key", type="password", value=st.session_state.get("api_key", "")
    )
    st.caption(
        "Get a free key at console.groq.com. Paste it here, or save it once in "
        "a `.env` file (see README) so you don't have to re-enter it."
    )
    st.divider()
    st.caption(f"Model: `{MODEL}`")
    if st.session_state.get("username"):
        st.divider()
        st.caption(f"👤 Signed in as **{st.session_state['username']}**")
        if st.button("Switch user", use_container_width=True):
            st.session_state["username"] = ""
            st.rerun()

# ---------------------------------------------------------------------------
# API key guard — stop early with a clear message if no key is available
# ---------------------------------------------------------------------------
if not (os.environ.get("GROQ_API_KEY") or st.session_state.get("api_key")):
    st.warning(
        "**Groq API key not found.**\n\n"
        "Add it in one of two ways:\n"
        "1. Paste it in the **sidebar** (quick, session-only).\n"
        "2. Copy `.env.example` → `.env`, fill in `GROQ_API_KEY=...`, and restart the app."
    )
    st.stop()

# ---------------------------------------------------------------------------
# Username gate — require a name before showing any app content
# ---------------------------------------------------------------------------
if not st.session_state["username"]:
    st.title("📘 AI Study Buddy")
    st.markdown("### Welcome! Enter your name to start your session.")
    col_u, col_b = st.columns([3, 1])
    with col_u:
        name_input = st.text_input("Your name", placeholder="e.g. Alice", label_visibility="collapsed")
    with col_b:
        if st.button("Start session", type="primary"):
            if name_input.strip():
                st.session_state["username"] = name_input.strip()
                st.rerun()
            else:
                st.warning("Please enter a name.")
    st.info(
        "Your quiz scores, streaks, and progress are saved under your name — "
        "use the same name each time to keep your history."
    )
    st.stop()

username: str = st.session_state["username"]

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
st.title("📘 AI Study Buddy")
st.caption(
    "Upload notes or paste them below, or just ask about a topic directly "
    "in the Explain tab — works for any subject, any level."
)

uploaded = st.file_uploader(
    "Upload notes (PDF, DOCX, or TXT) — optional", type=["pdf", "docx", "txt"]
)
if uploaded is not None and uploaded.name != st.session_state["last_uploaded_name"]:
    try:
        st.session_state["notes_text"] = extract_text_from_file(uploaded)
        st.session_state["last_uploaded_name"] = uploaded.name
    except Exception as e:
        st.error(f"Could not read that file: {e}")

notes = st.text_area(
    "Notes / syllabus",
    height=180,
    placeholder="Paste your notes here, or upload a file above...",
    key="notes_text",
)

tabs = st.tabs(
    [
        "Explain",
        "Quiz",
        "Revision plan",
        "Doubt chat",
        "Flashcards",
        "Feynman mode",
        "Concept map",
        "Progress",
        "Key topics (ML)",
    ]
)

# --- Explain -----------------------------------------------------------
with tabs[0]:
    level = st.radio(
        "Explanation level",
        options=["Like I'm 10", "High school", "University"],
        horizontal=True,
        key="explain_level",
    )
    topic = st.text_input(
        "Or ask about any topic directly (no notes needed)",
        placeholder="e.g. Newton's laws of motion, French Revolution, recursion...",
        key="explain_topic",
    )

    level_instructions = {
        "Like I'm 10": (
            "Explain it in the simplest possible way, like explaining to a 10 "
            "year old. Use short sentences and everyday analogies."
        ),
        "High school": (
            "Explain it clearly at a high school level. Use accurate "
            "terminology but keep it easy to follow, with a relatable example."
        ),
        "University": (
            "Explain it at an undergraduate university level. Use correct "
            "technical terminology and go into real depth and nuance."
        ),
    }

    if st.button("Explain", key="explain_btn"):
        source = notes.strip() or topic.strip()
        if not source:
            st.warning("Paste your notes above, or type a topic to ask about.")
        else:
            with st.spinner("Thinking..."):
                try:
                    clean_notes = sanitise_input(notes)
                    clean_topic = sanitise_input(topic)
                    instruction = level_instructions[level]
                    if clean_notes:
                        prompt = (
                            f"{instruction} Break it into small numbered points.\n\n"
                            f"Notes:\n{clean_notes}"
                        )
                        if clean_topic:
                            prompt += f"\n\nFocus especially on: {clean_topic}"
                    else:
                        prompt = (
                            f"{instruction} Break it into small numbered points.\n\n"
                            f"Topic: {clean_topic}"
                        )
                    result = ask(prompt)
                    st.markdown(result)
                    db.log_activity(engine, username, "explain")
                except Exception as e:
                    st.error(str(e))

# --- Quiz ----------------------------------------------------------------
with tabs[1]:
    quiz_mode = st.radio(
        "Quiz style",
        options=["Kahoot-style (timed, gamified)", "Classic (all questions at once)"],
        horizontal=True,
        key="quiz_mode",
    )
    st.caption(
        "Quizzes adapt to your past results, and wrong answers get feedback "
        "on the specific misconception behind that choice — not just 'incorrect'."
    )
    if st.button("Generate quiz", key="quiz_btn"):
        if not notes.strip():
            st.warning("Paste your notes first.")
        else:
            with st.spinner("Building your quiz..."):
                try:
                    weak_topics = db.get_recent_weak_topics(engine, username)
                    last_pct = db.get_last_score_percentage(engine, username)

                    adaptive_note = ""
                    if weak_topics:
                        adaptive_note += (
                            " Place extra emphasis on these topics the student "
                            f"has struggled with before: {', '.join(weak_topics)}."
                        )
                    if last_pct is not None:
                        if last_pct >= 80:
                            adaptive_note += (
                                " The student scored well last time, so make "
                                "these questions a bit more challenging."
                            )
                        elif last_pct < 50:
                            adaptive_note += (
                                " The student struggled last time, so keep "
                                "these questions more fundamental and clear."
                            )

                    raw = ask(
                        "Based on the following notes, generate exactly 5 multiple "
                        "choice questions. Each wrong option should represent a "
                        "realistic misconception a student might have, not just a "
                        "random distractor." + adaptive_note + " Respond ONLY with a "
                        'JSON object of this exact shape: {"questions": [{"question": '
                        '"...", "options": ["...","...","...","..."], "correct_index": '
                        '0, "option_feedback": ["...","...","...","..."], "topic": '
                        '"short topic name"}]}. option_feedback must have one entry '
                        "per option: for the correct option give a short affirmation "
                        "of why it's right, and for each wrong option explain the "
                        "specific misconception that would lead someone to pick it.\n\n"
                        f"Notes:\n{sanitise_input(notes)}",
                        json_mode=True,
                    )
                    data = safe_json_parse(raw, context="quiz")
                    st.session_state["quiz"] = data["questions"]
                    st.session_state["quiz_answers"] = {}
                    st.session_state["quiz_checked"] = False
                    st.session_state["kahoot_index"] = 0
                    st.session_state["kahoot_score"] = 0
                    st.session_state["kahoot_answered"] = False
                    st.session_state["kahoot_start_time"] = time.time()
                    st.session_state["kahoot_last_result"] = None
                    st.session_state["kahoot_finished"] = False
                except Exception as e:
                    st.error(f"Could not generate the quiz: {e}")

    quiz = st.session_state["quiz"]

    # =========================================================
    # Kahoot-style: one question at a time, timed, gamified
    # =========================================================
    if quiz and quiz_mode.startswith("Kahoot"):
        if st.session_state["kahoot_finished"]:
            st.balloons()
            st.markdown("## 🏁 Quiz complete!")
            st.metric("Total points", st.session_state["kahoot_score"])
            correct_count = sum(
                1 for r in st.session_state.get("kahoot_results", []) if r["correct"]
            )
            st.write(f"{correct_count} / {len(quiz)} correct")
            if st.button("Play again", key="kahoot_replay"):
                st.session_state["kahoot_index"] = 0
                st.session_state["kahoot_score"] = 0
                st.session_state["kahoot_answered"] = False
                st.session_state["kahoot_start_time"] = time.time()
                st.session_state["kahoot_last_result"] = None
                st.session_state["kahoot_finished"] = False
                st.rerun()
        else:
            idx = st.session_state["kahoot_index"]
            q = quiz[idx]

            st.progress((idx) / len(quiz))
            st.caption(f"Question {idx + 1} of {len(quiz)}  •  Score: {st.session_state['kahoot_score']}")
            st.markdown(f"### {q['question']}")

            if not st.session_state["kahoot_answered"]:
                if st.session_state["kahoot_start_time"] is None:
                    st.session_state["kahoot_start_time"] = time.time()

                st_autorefresh(interval=500, key=f"timer_{idx}")
                elapsed = time.time() - st.session_state["kahoot_start_time"]
                remaining = max(0, KAHOOT_TIME_LIMIT - elapsed)
                st.progress(remaining / KAHOOT_TIME_LIMIT)
                st.markdown(f"**⏱️ {int(remaining) + 1}s left**")

                if remaining <= 0:
                    st.session_state["kahoot_answered"] = True
                    st.session_state["kahoot_last_result"] = {
                        "picked": None,
                        "correct": False,
                        "points": 0,
                    }
                    weak = q.get("topic", "general")
                    results = st.session_state.setdefault("kahoot_results", [])
                    results.append({"correct": False, "topic": weak})
                    st.rerun()
                else:
                    cols = st.columns(2)
                    for opt_i, option in enumerate(q["options"]):
                        emoji, color = OPTION_STYLES[opt_i % len(OPTION_STYLES)]
                        with cols[opt_i % 2]:
                            if st.button(
                                f"{emoji} {option}", key=f"kahoot_opt_{idx}_{opt_i}", use_container_width=True
                            ):
                                time_taken = time.time() - st.session_state["kahoot_start_time"]
                                is_correct = opt_i == q["correct_index"]
                                if is_correct:
                                    speed_fraction = max(0.0, 1 - (time_taken / KAHOOT_TIME_LIMIT))
                                    points = int(
                                        KAHOOT_MIN_POINTS
                                        + speed_fraction * (KAHOOT_MAX_POINTS - KAHOOT_MIN_POINTS)
                                    )
                                else:
                                    points = 0
                                st.session_state["kahoot_score"] += points
                                st.session_state["kahoot_answered"] = True
                                st.session_state["kahoot_last_result"] = {
                                    "picked": opt_i,
                                    "correct": is_correct,
                                    "points": points,
                                }
                                results = st.session_state.setdefault("kahoot_results", [])
                                results.append(
                                    {"correct": is_correct, "topic": q.get("topic", "general")}
                                )
                                st.rerun()
            else:
                result = st.session_state["kahoot_last_result"]
                if result["correct"]:
                    st.success(f"✅ Correct! +{result['points']} points")
                elif result["picked"] is None:
                    st.error("⏰ Time's up!")
                else:
                    st.error("❌ Not quite.")

                st.info(f"Correct answer: **{q['options'][q['correct_index']]}**")
                feedback = q.get("option_feedback")
                if feedback and result["picked"] is not None and result["picked"] < len(feedback):
                    st.caption(feedback[result["picked"]])
                elif feedback:
                    st.caption(feedback[q["correct_index"]])

                is_last = idx == len(quiz) - 1
                if st.button("Finish" if is_last else "Next question", key=f"kahoot_next_{idx}"):
                    if is_last:
                        results = st.session_state.get("kahoot_results", [])
                        correct_count = sum(1 for r in results if r["correct"])
                        weak = [r["topic"] for r in results if not r["correct"]]
                        db.log_quiz_attempt(engine, username, correct_count, len(quiz), weak)
                        st.session_state["kahoot_finished"] = True
                    else:
                        st.session_state["kahoot_index"] += 1
                        st.session_state["kahoot_answered"] = False
                        st.session_state["kahoot_start_time"] = time.time()
                        st.session_state["kahoot_last_result"] = None
                    st.rerun()

    # =========================================================
    # Classic: all questions on one page
    # =========================================================
    elif quiz:
        for i, q in enumerate(quiz):
            st.markdown(f"**{i + 1}. {q['question']}**")
            choice = st.radio(
                "Select an answer",
                options=list(range(len(q["options"]))),
                format_func=lambda idx, opts=q["options"]: opts[idx],
                key=f"q_{i}",
                index=st.session_state["quiz_answers"].get(i),
                label_visibility="collapsed",
            )
            st.session_state["quiz_answers"][i] = choice
            if st.session_state["quiz_checked"]:
                if choice == q["correct_index"]:
                    st.success("Correct!")
                else:
                    st.error(f"Not quite. Correct answer: {q['options'][q['correct_index']]}")
                feedback = q.get("option_feedback")
                if feedback and choice is not None and choice < len(feedback):
                    st.caption(feedback[choice])
            st.divider()

        if not st.session_state["quiz_checked"]:
            if st.button("Check answers"):
                st.session_state["quiz_checked"] = True

                score = sum(
                    1
                    for i, q in enumerate(quiz)
                    if st.session_state["quiz_answers"].get(i) == q["correct_index"]
                )
                weak = [
                    q.get("topic", "general")
                    for i, q in enumerate(quiz)
                    if st.session_state["quiz_answers"].get(i) != q["correct_index"]
                ]
                db.log_quiz_attempt(engine, username, score, len(quiz), weak)
                st.rerun()
        else:
            score = sum(
                1
                for i, q in enumerate(quiz)
                if st.session_state["quiz_answers"].get(i) == q["correct_index"]
            )
            st.metric("Score", f"{score} / {len(quiz)}")

# --- Revision plan ---------------------------------------------------------
with tabs[2]:
    if st.button("Create revision plan", key="plan_btn"):
        if not notes.strip():
            st.warning("Paste your notes first.")
        else:
            with st.spinner("Building your plan..."):
                try:
                    weak_topics = db.get_recent_weak_topics(engine, username)
                    focus_note = (
                        f" Give extra revision time to these topics the student "
                        f"has struggled with in past quizzes: {', '.join(weak_topics)}."
                        if weak_topics
                        else ""
                    )
                    result = ask(
                        "Create a focused revision plan for a student based on "
                        "these notes. Break it into days, and under each day list "
                        "2-4 short actionable tasks. Keep it concise." + focus_note
                        + f"\n\nNotes:\n{sanitise_input(notes)}"
                    )
                    st.markdown(result)
                    db.log_activity(engine, username, "plan")
                except Exception as e:
                    st.error(str(e))

# --- Doubt chat --------------------------------------------------------
with tabs[3]:
    mode = st.radio(
        "Mode",
        options=["Direct answers", "Socratic (guide me, don't just tell me)"],
        horizontal=True,
        key="chat_mode",
    )

    for msg in st.session_state["chat"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["text"])

    doubt = st.chat_input("Type your question...")
    if doubt:
        st.session_state["chat"].append({"role": "user", "text": doubt})
        with st.chat_message("user"):
            st.markdown(doubt)
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    if mode.startswith("Socratic"):
                        style_instruction = (
                            "Use the Socratic method. Do not give the full direct "
                            "answer right away. Instead, ask a guiding question or "
                            "give a small hint that pushes the student to work "
                            "through it themselves. Only give the complete direct "
                            "answer if the student explicitly asks you to just tell "
                            "them, or after they've made a genuine attempt and are "
                            "still stuck."
                        )
                    else:
                        style_instruction = "Answer directly and clearly."

                    context = (
                        f"You are a doubt-solving assistant for a student. Use "
                        f"these notes as context when relevant:\n{sanitise_input(notes)}\n\n"
                        if notes.strip()
                        else "You are a doubt-solving assistant for a student.\n\n"
                    )
                    history = "\n".join(
                        f"{m['role']}: {m['text']}" for m in st.session_state["chat"][-10:]
                    )
                    reply = ask(
                        f"{context}{style_instruction}\n\nConversation so far:\n"
                        f"{history}\n\nReply to the student's latest message."
                    )
                    st.markdown(reply)
                    st.session_state["chat"].append(
                        {"role": "assistant", "text": reply}
                    )
                    db.log_activity(engine, username, "chat")
                except Exception as e:
                    st.error(str(e))

# --- Flashcards ----------------------------------------------------------
with tabs[4]:
    if st.button("Generate flashcards", key="fc_btn"):
        if not notes.strip():
            st.warning("Paste your notes first.")
        else:
            with st.spinner("Building your flashcards..."):
                try:
                    raw = ask(
                        "Based on the following notes, create 8 flashcards for "
                        "studying. Respond ONLY with a JSON object of this exact "
                        'shape: {"cards": [{"front": "question or term", "back": '
                        '"answer or definition"}]}\n\n'
                        f"Notes:\n{sanitise_input(notes)}",
                        json_mode=True,
                    )
                    data = safe_json_parse(raw, context="flashcards")
                    st.session_state["fc_cards"] = data["cards"]
                    st.session_state["fc_index"] = 0
                    st.session_state["fc_revealed"] = False
                    db.log_activity(engine, username, "flashcards")
                except Exception as e:
                    st.error(f"Could not generate flashcards: {e}")

    cards = st.session_state["fc_cards"]
    if cards:
        idx = st.session_state["fc_index"]
        card = cards[idx]
        st.caption(f"Card {idx + 1} of {len(cards)}")

        content = card["back"] if st.session_state["fc_revealed"] else card["front"]
        st.markdown(
            f"<div style='border:1px solid #444;border-radius:8px;padding:2rem;"
            f"text-align:center;font-size:1.2rem;min-height:100px;'>{content}</div>",
            unsafe_allow_html=True,
        )

        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("Previous", disabled=idx == 0):
                st.session_state["fc_index"] -= 1
                st.session_state["fc_revealed"] = False
                st.rerun()
        with col2:
            if st.button("Flip"):
                st.session_state["fc_revealed"] = not st.session_state["fc_revealed"]
                st.rerun()
        with col3:
            if st.button("Next", disabled=idx == len(cards) - 1):
                st.session_state["fc_index"] += 1
                st.session_state["fc_revealed"] = False
                st.rerun()

# --- Feynman mode ----------------------------------------------------------
with tabs[5]:
    st.caption(
        "The Feynman technique: explain a concept in your own words, as if "
        "teaching someone else. Gaps in your explanation reveal gaps in your "
        "understanding — this often teaches you faster than reading answers."
    )
    fy_topic = st.text_input(
        "What are you explaining?",
        placeholder="e.g. Photosynthesis, TCP vs UDP, Newton's second law...",
        key="feynman_topic",
    )
    fy_explanation = st.text_area(
        "Your explanation, in your own words",
        height=150,
        placeholder="Explain it like you're teaching a friend who's never heard of it...",
        key="feynman_text",
    )

    if st.button("Get feedback", key="feynman_btn"):
        if not fy_explanation.strip():
            st.warning("Write your explanation first.")
        else:
            with st.spinner("Reviewing your explanation..."):
                try:
                    context = f"Reference notes:\n{sanitise_input(notes)}\n\n" if notes.strip() else ""
                    topic_line = f"Topic: {sanitise_input(fy_topic)}\n\n" if fy_topic.strip() else ""
                    raw = ask(
                        f"{context}{topic_line}A student is using the Feynman "
                        "technique, explaining a concept in their own words. "
                        "Evaluate their explanation. Respond ONLY with a JSON "
                        'object of this exact shape: {"understanding_score": '
                        '0-100, "whats_correct": ["..."], "whats_missing": '
                        '["..."], "misconceptions": ["..."], "simple_analogy": '
                        '"..."}\n\n'
                        f"Student's explanation:\n{sanitise_input(fy_explanation)}",
                        json_mode=True,
                    )
                    data = safe_json_parse(raw, context="feynman feedback")

                    st.metric("Understanding score", f"{data['understanding_score']}/100")

                    if data.get("whats_correct"):
                        st.markdown("**What you got right**")
                        for item in data["whats_correct"]:
                            st.markdown(f"- {item}")

                    if data.get("whats_missing"):
                        st.markdown("**What's missing**")
                        for item in data["whats_missing"]:
                            st.markdown(f"- {item}")

                    if data.get("misconceptions"):
                        st.markdown("**Misconceptions to fix**")
                        for item in data["misconceptions"]:
                            st.markdown(f"- {item}")

                    if data.get("simple_analogy"):
                        st.info(data["simple_analogy"])

                    db.log_activity(engine, username, "feynman")
                except Exception as e:
                    st.error(str(e))

# --- Concept map -------------------------------------------------------
with tabs[6]:
    st.caption(
        "An interactive concept map generated from your notes — drag the "
        "nodes around to explore how ideas connect."
    )
    if st.button("Generate concept map", key="map_btn"):
        if not notes.strip():
            st.warning("Paste your notes first.")
        else:
            with st.spinner("Mapping the concepts..."):
                try:
                    raw = ask(
                        "Based on the following notes, extract the key concepts "
                        "and how they relate to each other. Respond ONLY with a "
                        'JSON object of this exact shape: {"nodes": [{"id": 1, '
                        '"label": "concept name"}], "edges": [{"from": 1, "to": '
                        '2, "label": "short relationship"}]}. Include 6 to 12 '
                        "nodes and only the most important relationships.\n\n"
                        f"Notes:\n{sanitise_input(notes)}",
                        json_mode=True,
                    )
                    data = safe_json_parse(raw, context="concept map")
                    st.session_state["concept_map"] = data
                    db.log_activity(engine, username, "concept_map")
                except Exception as e:
                    st.error(f"Could not build the concept map: {e}")

    graph = st.session_state["concept_map"]
    if graph:
        nodes = [
            Node(id=str(n["id"]), label=n["label"], size=20, color="#4F46E5")
            for n in graph["nodes"]
        ]
        edges = [
            Edge(source=str(e["from"]), target=str(e["to"]), label=e.get("label", ""))
            for e in graph["edges"]
        ]
        config = Config(
            width=700,
            height=500,
            directed=True,
            physics=True,
            hierarchical=False,
        )
        agraph(nodes=nodes, edges=edges, config=config)

# --- Progress --------------------------------------------------------------
with tabs[7]:
    streak = db.get_streak(engine, username)
    quiz_count, avg_score = db.get_quiz_stats(engine, username)

    col1, col2, col3 = st.columns(3)
    col1.metric("Current streak", f"{streak} day{'s' if streak != 1 else ''}")
    col2.metric("Quizzes taken", quiz_count)
    col3.metric("Average score", f"{avg_score}%" if avg_score is not None else "—")

    history = db.get_score_history(engine, username)
    if history:
        df = pd.DataFrame(history, columns=["timestamp", "score", "total"])
        df["percent"] = (df["score"] / df["total"] * 100).round(0)
        st.line_chart(df.set_index("timestamp")["percent"])
    else:
        st.caption("Take a quiz to start tracking your progress here.")

    weak_topics = db.get_recent_weak_topics(engine, username)
    if weak_topics:
        st.markdown("**Topics to review**")
        st.write(", ".join(weak_topics))

    with st.expander("Debug: activity log"):
        st.caption(
            "If your streak looks wrong, check that the dates below match the "
            "days you actually used the app, and that this app is always run "
            "from the same project folder (a new folder means a fresh, empty "
            "`study_buddy.db`)."
        )
        active_days = db.get_active_days(engine, username)
        st.write(active_days if active_days else "No activity recorded yet.")

# --- Key topics (local ML, no API) --------------------------------------
with tabs[8]:
    st.caption(
        "This tab makes no API call — it uses TF-IDF (scikit-learn) to pull out "
        "the most important keywords from your notes locally."
    )
    if st.button("Extract key topics", key="ml_btn"):
        if not notes.strip():
            st.warning("Paste your notes first.")
        else:
            keywords = extract_keywords(notes)
            st.write(", ".join(keywords))