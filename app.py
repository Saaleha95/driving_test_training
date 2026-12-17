import os
import random

from flask import (Flask, Response, abort, redirect, render_template,
                   request, session, url_for)

# The question bank lives in questions.py (cut ALL_QUESTIONS out of your old app.py).
from questions import ALL_QUESTIONS

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────
SITE = "https://drivingtestcayman.online"
DEBUG = os.environ.get("FLASK_DEBUG") == "1"

app = Flask(__name__)

_secret = os.environ.get("SECRET_KEY")
if not _secret:
    if DEBUG:
        _secret = "dev-only-key-not-for-production"
    else:
        raise RuntimeError("Set the SECRET_KEY environment variable.")
app.secret_key = _secret

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=not DEBUG,
    SEND_FILE_MAX_AGE_DEFAULT=60 * 60 * 24 * 7,  # cache /static for 7 days
)

# Optional gzip: pip install flask-compress
try:
    from flask_compress import Compress
    Compress(app)
except ImportError:
    pass

LETTERS = ["A", "B", "C", "D"]
PASS_RATE = 0.80
QUESTIONS_PER_TEST = 25
QUESTIONS_BY_ID = {q["id"]: q for q in ALL_QUESTIONS}

# Questions shown (with answers) on the public practice page.
# Verify each one against the official handbook before publishing.
SAMPLE_IDS = [31, 54, 55, 57, 58, 84, 87, 92, 93, 98]

# ─────────────────────────────────────────────
# PUBLIC SEO PAGES  (one entry = one indexable URL)
# Body text goes in templates/pages/<slug>.html (optional; missing = skipped)
# "updated" = date you last reviewed the content (YYYY-MM-DD). Change it when you edit.
# ─────────────────────────────────────────────
PAGES = {
    "cayman-driving-test-questions": {
        "title": "Cayman Driving Test Questions & Answers (Free Practice)",
        "description": "Free practice questions for the Cayman Islands driving theory test, with answers. Take a timed mock test now.",
        "h1": "Cayman Islands Driving Test Questions",
        "updated": "2026-12-17",
        "show_sample": True,
    },
    "cayman-road-signs": {
        "title": "Cayman Road Signs and Their Meanings",
        "description": "A guide to road signs and road markings in the Cayman Islands.",
        "h1": "Cayman Road Signs and Meanings",
        "updated": "2026-12-17",
    },
    "cayman-learner-permit": {
        "title": "How to Get a Learner's Permit in the Cayman Islands",
        "description": "Requirements, steps and what to bring to get your Cayman learner's permit and book your driving test.",
        "h1": "Cayman Learner's Permit: Requirements and Steps",
        "updated": "2026-12-17",
    },
}


# ─────────────────────────────────────────────
# HOOKS
# ─────────────────────────────────────────────
@app.before_request
def redirect_www():
    """One canonical host: www.example -> example."""
    if request.host.startswith("www."):
        return redirect(request.url.replace("//www.", "//", 1), code=301)


@app.context_processor
def inject_globals():
    """Make PAGES available in every template (used by the footer links in base.html)."""
    return {"pages": PAGES}


NOINDEX_PATHS = {"/start", "/question", "/answer", "/results"}


@app.after_request
def add_headers(resp):
    if request.path in NOINDEX_PATHS:
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


# ─────────────────────────────────────────────
# QUIZ ROUTES
# ─────────────────────────────────────────────
def pick_questions(mode):
    if mode == "ppt1":
        return [q for q in ALL_QUESTIONS if q["id"] <= 25]
    if mode == "ppt2":
        return [q for q in ALL_QUESTIONS if 26 <= q["id"] <= 50]
    if mode == "extra":
        return [q for q in ALL_QUESTIONS if q["id"] > 50][:QUESTIONS_PER_TEST]
    if mode == "all":
        return random.sample(ALL_QUESTIONS, min(40, len(ALL_QUESTIONS)))
    return random.sample(ALL_QUESTIONS, QUESTIONS_PER_TEST)  # "random" / default


def active_quiz():
    """Return (qids, current) or None if there is no usable quiz in the session."""
    qids = session.get("qids", [])
    current = session.get("current", 0)
    if not qids or current >= len(qids):
        return None
    return qids, current


@app.route("/")
def home():
    session.clear()
    return render_template("home.html", total=len(ALL_QUESTIONS),
                           canonical=SITE + "/", pages=PAGES)


@app.route("/start", methods=["POST"])
def start():
    mode = request.form.get("mode", "random")
    selected = pick_questions(mode)

    # Store IDs only: keeps the session cookie tiny (browser limit is ~4 KB).
    session["qids"] = [q["id"] for q in selected]
    session["current"] = 0
    session["score"] = 0
    session["answers"] = []  # [{"qid": 12, "selected": 2}, ...]
    session["mode"] = mode
    return redirect(url_for("question"))


@app.route("/question")
def question():
    state = active_quiz()
    if not state:
        return redirect(url_for("home"))
    qids, current = state
    q = QUESTIONS_BY_ID[qids[current]]
    return render_template(
        "question.html",
        q=q,
        current=current + 1,
        total=len(qids),
        score=session.get("score", 0),
        letters=LETTERS,
        pct=round((current / len(qids)) * 100),
    )


@app.route("/answer", methods=["POST"])
def answer():
    state = active_quiz()
    if not state:
        return redirect(url_for("home"))
    qids, current = state
    q = QUESTIONS_BY_ID[qids[current]]

    try:
        selected = int(request.form.get("selected", -1))
    except ValueError:
        selected = -1
    if not 0 <= selected < len(q["options"]):
        return redirect(url_for("question"))  # invalid choice: ask again

    correct = q["correct"]
    is_correct = selected == correct
    if is_correct:
        session["score"] = session.get("score", 0) + 1

    answers = session.get("answers", [])
    answers.append({"qid": q["id"], "selected": selected})
    session["answers"] = answers
    session["current"] = current + 1

    return render_template(
        "feedback.html",
        q=q,
        selected=selected,
        correct=correct,
        is_correct=is_correct,
        current=current + 1,
        total=len(qids),
        score=session.get("score", 0),
        letters=LETTERS,
        is_last=(current + 1 >= len(qids)),
    )


@app.route("/results")
def results():
    qids = session.get("qids", [])
    if not qids:
        return redirect(url_for("home"))

    # Rebuild full answer detail from IDs (same shape the template used before).
    answers = []
    for a in session.get("answers", []):
        q = QUESTIONS_BY_ID.get(a["qid"])
        if not q:
            continue
        answers.append({
            "qid": q["id"],
            "title": q["title"],
            "selected": a["selected"],
            "correct": q["correct"],
            "options": q["options"],
            "is_correct": a["selected"] == q["correct"],
        })

    score = session.get("score", 0)
    total = len(qids)
    pass_needed = round(total * PASS_RATE)
    return render_template(
        "results.html",
        score=score,
        total=total,
        pass_needed=pass_needed,
        passed=score >= pass_needed,
        pct=round((score / total) * 100),
        answers=answers,
        letters=LETTERS,
    )


# ─────────────────────────────────────────────
# SEO: robots.txt, sitemap.xml, public pages
# ─────────────────────────────────────────────
@app.route("/robots.txt")
def robots():
    body = (
        "User-agent: *\n"
        "Disallow: /start\n"
        "Disallow: /question\n"
        "Disallow: /answer\n"
        "Disallow: /results\n"
        f"Sitemap: {SITE}/sitemap.xml\n"
    )
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    latest = max(p["updated"] for p in PAGES.values())
    entries = [(SITE + "/", latest)] + [
        (f"{SITE}/{slug}", p["updated"]) for slug, p in PAGES.items()
    ]
    body = "".join(
        f"<url><loc>{loc}</loc><lastmod>{mod}</lastmod></url>" for loc, mod in entries
    )
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           f"{body}</urlset>")
    return Response(xml, mimetype="application/xml")


@app.route("/<slug>")
def page(slug):
    p = PAGES.get(slug)
    if not p:
        abort(404)

    sample, faq_items = [], []
    if p.get("show_sample"):
        sample = [QUESTIONS_BY_ID[i] for i in SAMPLE_IDS if i in QUESTIONS_BY_ID]
        faq_items = [{
            "@type": "Question",
            "name": q["title"],
            "acceptedAnswer": {"@type": "Answer", "text": q["options"][q["correct"]]},
        } for q in sample]

    return render_template(
        "page.html",
        p=p, slug=slug,
        canonical=f"{SITE}/{slug}",
        sample=sample, faq_items=faq_items,
        letters=LETTERS, pages=PAGES,
    )


if __name__ == "__main__":
    app.run(debug=DEBUG, port=5000)
