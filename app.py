from flask import Flask, render_template, request, jsonify
import os
import subprocess
import tempfile
import shutil
import re
import json
import base64
import uuid
from datetime import datetime, timezone
import time
import traceback
import anthropic

try:
    import openai as _openai_lib
    _openai_available = True
except ImportError:
    _openai_lib = None
    _openai_available = False

try:
    from duckduckgo_search import DDGS
    _ddgs_available = True
except ImportError:
    _ddgs_available = False

app = Flask(__name__)

EMAILS = [
    "alex.doe@example.com",
    "alex.doe@university.edu",
    "alex@personal-domain.dev",
]

CONCENTRATIONS = [
    "Machine Learning",
    "Data Science",
    "Software Engineering",
]

GRADUATION_DATE_DEFAULT = "Expected May 2027"

EXPERIENCES = [
    {
        "id": "data_lab",
        "name": "Data Systems Lab - Research Assistant (Jan 2026-Present)",
        "description": (
            "Built data quality checks and forecasting baselines for a high-volume event dataset. "
            "Designed reproducible experiments, tracked model metrics, and improved validation "
            "coverage across multiple data sources."
        ),
    },
    {
        "id": "software_internship",
        "name": "ExampleTech - Software Engineering Intern (Jun-Aug 2025)",
        "description": (
            "Implemented backend APIs, added integration tests, and improved deployment reliability "
            "for an internal analytics service. Reduced manual review time by automating recurring "
            "data validation tasks."
        ),
    },
    {
        "id": "ml_capstone",
        "name": "Machine Learning Capstone - Student Researcher (Sep-Dec 2025)",
        "description": (
            "Trained and evaluated classification models on noisy tabular data. Compared baseline "
            "models, gradient boosting, and neural networks, then summarized tradeoffs for a "
            "non-technical stakeholder audience."
        ),
    },
    {
        "id": "student_org",
        "name": "Student Technology Club - Project Lead (Sep 2024-May 2025)",
        "description": (
            "Led a small team building workshops and open-source examples for students learning "
            "Python, data visualization, and web development."
        ),
    },
]

COURSES_MAX_LEN = 100
SKILLS_MAX_LEN = 180
SELECTED_PROJECT_COUNT = 2

PROGRAMMING_SKILLS_DEFAULT = "Python, C++, SQL, Git/GitHub, Linux/Bash"
LIBRARIES_DEFAULT = "NumPy, Pandas, Matplotlib, scikit-learn, PyTorch, FastAPI, Flask"

COLUMBIA_PRESETS = [
    "Algorithms, Machine Learning, Databases, Distributed Systems, Statistics",
    "Deep Learning, Natural Language Processing, Data Mining, Cloud Computing",
    "Optimization, Simulation, Reinforcement Learning, Applied Probability",
]

TELECOM_PRESETS = [
    "Linear Algebra, Probability, Statistics, Software Engineering, Data Structures",
    "Operating Systems, Networks, Web Development, Numerical Methods",
]

# ── Data files ───────────────────────────────────────────────────────────────

DATA_DIR          = os.path.dirname(os.path.abspath(__file__))
PROJECTS_FILE     = os.path.join(DATA_DIR, "projects.json")
CL_MODELS_FILE    = os.path.join(DATA_DIR, "cl_models.json")
CL_TEMPLATES_FILE = os.path.join(DATA_DIR, "cl_templates.json")
CL_PROMPTS_FILE   = os.path.join(DATA_DIR, "cl_prompts.json")
EXP_DESC_FILE     = os.path.join(DATA_DIR, "experiences_desc.json")

DEFAULT_CL_MODELS = [
    "claude-opus-4-7",
    "claude-sonnet-4-6",
    "claude-haiku-4-5-20251001",
    "gpt-4o",
    "gpt-4o-mini",
]

_OPENAI_PREFIXES = ('gpt-', 'o1', 'o3', 'o4')

def _is_openai_model(model: str) -> bool:
    return any(model.startswith(p) for p in _OPENAI_PREFIXES)

def _oai_max_tokens(model: str, n: int) -> dict:
    return {"max_completion_tokens": n}

HISTORY_DIR  = os.path.join(DATA_DIR, "resume_history")
HISTORY_FILE = os.path.join(DATA_DIR, "resume_history.json")
HISTORY_MAX  = 10


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_projects():
    return load_json(PROJECTS_FILE, {"projects": []})["projects"]


def save_projects(projects):
    save_json(PROJECTS_FILE, {"projects": projects})


def load_experiences():
    """Return EXPERIENCES with descriptions overridden by any user edits."""
    overrides = load_json(EXP_DESC_FILE, {})
    result = []
    for e in EXPERIENCES:
        exp = dict(e)
        if e["id"] in overrides:
            exp["description"] = overrides[e["id"]]
        result.append(exp)
    return result


def _latex_escape(text):
    return (text
            .replace("&", r"\&")
            .replace("%", r"\%")
            .replace("$", r"\$")
            .replace("_", r"\_")
            .replace("#", r"\#"))


def build_project_latex(project):
    name   = _latex_escape(project["name"])
    skills = _latex_escape(", ".join(project.get("skills", [])))
    date   = _latex_escape(project.get("date_display", ""))
    items  = project.get("items", [])
    items_latex = "\n    ".join(f"\\resumeItem{{{item}}}" for item in items)
    return (
        "\\resumeProjectHeading\n"
        f"  {{\\textbf{{{name}}} $|$ \\emph{{{skills}}}}}{{\\emph{{{date}}}}}\n"
        "  \\resumeItemListStart\n"
        f"    {items_latex}\n"
        "  \\resumeItemListEnd"
    )


def load_history():
    os.makedirs(HISTORY_DIR, exist_ok=True)
    return load_json(HISTORY_FILE, {"entries": []})


def save_to_history(filename, latex, pdf_bytes):
    os.makedirs(HISTORY_DIR, exist_ok=True)
    history = load_history()
    entry_id = str(uuid.uuid4())
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")

    pdf_path = os.path.join(HISTORY_DIR, f"{entry_id}.pdf")
    with open(pdf_path, "wb") as f:
        f.write(pdf_bytes)

    history["entries"].insert(0, {
        "id": entry_id,
        "timestamp": ts,
        "filename": filename,
        "latex": latex,
    })

    removed = history["entries"][HISTORY_MAX:]
    history["entries"] = history["entries"][:HISTORY_MAX]
    for old in removed:
        old_pdf = os.path.join(HISTORY_DIR, f"{old['id']}.pdf")
        if os.path.exists(old_pdf):
            os.remove(old_pdf)

    save_json(HISTORY_FILE, history)
    return entry_id


# ── Resume routes ────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template(
        "index.html",
        emails=EMAILS,
        columbia_presets=COLUMBIA_PRESETS,
        telecom_presets=TELECOM_PRESETS,
        courses_max_len=COURSES_MAX_LEN,
        skills_max_len=SKILLS_MAX_LEN,
        programming_skills_default=PROGRAMMING_SKILLS_DEFAULT,
        libraries_default=LIBRARIES_DEFAULT,
        concentrations=CONCENTRATIONS,
        selected_project_count=SELECTED_PROJECT_COUNT,
    )


@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json()

    email            = data.get("email")
    grad_date        = GRADUATION_DATE_DEFAULT
    concentration    = data.get("concentration")
    selected_ids     = data.get("projects", [])
    columbia_courses = (data.get("columbia_courses") or "").strip()
    telecom_courses  = (data.get("telecom_courses") or "").strip()
    programming_skills = (data.get("programming_skills") or "").strip()
    libraries          = (data.get("libraries") or "").strip()
    paper_format     = data.get("paper_format", "letter")
    filename         = (data.get("filename") or "resume").strip()

    filename = re.sub(r'[^\w\-. ]', '', filename).strip() or "resume"
    if not filename.endswith(".pdf"):
        filename += ".pdf"

    if email not in EMAILS:
        return jsonify({"error": "Invalid email"}), 400
    if concentration not in CONCENTRATIONS:
        return jsonify({"error": "Invalid concentration"}), 400
    if len(selected_ids) != SELECTED_PROJECT_COUNT:
        return jsonify({"error": f"Exactly {SELECTED_PROJECT_COUNT} projects must be selected"}), 400
    if not columbia_courses:
        return jsonify({"error": "Graduate coursework cannot be empty"}), 400
    if not telecom_courses:
        return jsonify({"error": "Undergraduate coursework cannot be empty"}), 400
    if not programming_skills:
        return jsonify({"error": "Programming skills cannot be empty"}), 400
    if not libraries:
        return jsonify({"error": "Libraries cannot be empty"}), 400
    if len(columbia_courses) > COURSES_MAX_LEN:
        return jsonify({"error": f"Graduate coursework exceeds {COURSES_MAX_LEN} characters"}), 400
    if len(telecom_courses) > COURSES_MAX_LEN:
        return jsonify({"error": f"Undergraduate coursework exceeds {COURSES_MAX_LEN} characters"}), 400
    if len(programming_skills) > SKILLS_MAX_LEN:
        return jsonify({"error": f"Programming skills exceeds {SKILLS_MAX_LEN} characters"}), 400
    if len(libraries) > SKILLS_MAX_LEN:
        return jsonify({"error": f"Libraries exceeds {SKILLS_MAX_LEN} characters"}), 400
    if paper_format not in ("letter", "a4"):
        return jsonify({"error": "Invalid paper format"}), 400

    all_projects = load_projects()
    selected = [p for p in all_projects if p["id"] in selected_ids]
    if len(selected) != SELECTED_PROJECT_COUNT:
        return jsonify({"error": "One or more project IDs not found"}), 400
    selected.sort(key=lambda p: p["sort_date"], reverse=True)

    try:
        tex = build_latex(
            email=email,
            grad_date=grad_date,
            concentration=concentration,
            projects=selected,
            columbia_courses=columbia_courses,
            telecom_courses=telecom_courses,
            programming_skills=programming_skills,
            libraries=libraries,
            paper_format=paper_format,
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 500

    pdf_bytes, error = compile_latex(tex)
    if error:
        return jsonify({"error": error}), 500

    save_to_history(filename, tex, pdf_bytes)
    pdf_b64 = base64.standard_b64encode(pdf_bytes).decode("utf-8")
    return jsonify({"pdf_base64": pdf_b64, "latex": tex})


def build_latex(email, grad_date, concentration, projects, columbia_courses, telecom_courses,
                paper_format="letter", programming_skills=PROGRAMMING_SKILLS_DEFAULT,
                libraries=LIBRARIES_DEFAULT):
    tex_path = os.path.join(os.path.dirname(__file__), "default_resume.tex")
    with open(tex_path, encoding="utf-8") as f:
        tex = f.read()

    if paper_format == "a4":
        tex = tex.replace("letterpaper,11pt", "a4paper,11pt")

    email_latex = _latex_escape(email)
    tex, count = re.subn(
        r"\\href\{mailto:[^}]+\}\{\\underline\{[^}]+\}\}",
        lambda _: rf"\href{{mailto:{email_latex}}}{{\underline{{{email_latex}}}}}",
        tex,
        count=1,
    )
    if count != 1:
        raise ValueError("Could not find the email placeholder in default_resume.tex")

    grad_latex = _latex_escape(grad_date)
    tex, count = re.subn(
        r"(Sep \d{4} -- )Expected [A-Za-z]{3,9} \d{4}",
        lambda m: m.group(1) + grad_latex,
        tex,
        count=1,
    )
    if count != 1:
        raise ValueError("Could not find the graduation date in default_resume.tex")

    concentration_latex = _latex_escape(concentration)
    tex, count = re.subn(
        r"(MS in [^{}]*(?:, |\s*\()Concentration in )[^,)}]+((?:, GPA: [^}]*)?\)?)",
        lambda m: m.group(1) + concentration_latex + m.group(2),
        tex,
        count=1,
    )
    if count != 1:
        raise ValueError("Could not find the concentration in default_resume.tex")

    course_values = iter([_latex_escape(columbia_courses), _latex_escape(telecom_courses)])

    def replace_coursework(_):
        return r"\resumeItem{Coursework: " + next(course_values) + "}"

    tex, count = re.subn(
        r"\\resumeItem\{Coursework: [^{}]*\}",
        replace_coursework,
        tex,
        count=2,
    )
    if count != 2:
        raise ValueError("Could not find both coursework lines in default_resume.tex")

    def replace_skill_line(label, value):
        nonlocal tex
        tex, count = re.subn(
            rf"(\\textbf\{{{re.escape(label)}\}}\{{: )[^}}]*(\}}\s*\\\\)",
            lambda m: m.group(1) + _latex_escape(value) + m.group(2),
            tex,
            count=1,
        )
        if count != 1:
            raise ValueError(f"Could not find the {label} line in default_resume.tex")

    replace_skill_line("Programming Skills", programming_skills)
    replace_skill_line("Libraries", libraries)

    projects_latex = "\n\n".join(build_project_latex(p) for p in projects)
    new_projects_section = (
        "%-----------PROJECTS-----------\n"
        r"\section{SELECTED PROJECTS}" + "\n"
        r"\resumeSubHeadingListStart" + "\n\n"
        + projects_latex + "\n\n"
        + r"\resumeSubHeadingListEnd"
    )
    tex = re.sub(
        r"%-----------PROJECTS-----------\n"
        r"\\section\{SELECTED PROJECTS\}.*?\\resumeSubHeadingListEnd",
        lambda _: new_projects_section,
        tex,
        flags=re.DOTALL,
    )

    return tex


def compile_latex(tex_content):
    tmpdir = tempfile.mkdtemp()
    try:
        tex_path = os.path.join(tmpdir, "document.tex")
        pdf_path = os.path.join(tmpdir, "document.pdf")

        with open(tex_path, "w", encoding="utf-8") as f:
            f.write(tex_content)

        for _ in range(2):
            try:
                result = subprocess.run(
                    [
                        "pdflatex",
                        "-interaction=nonstopmode",
                        "-output-directory", tmpdir,
                        tex_path,
                    ],
                    capture_output=True,
                    text=True,
                    cwd=tmpdir,
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                return None, "pdflatex timed out after 60 seconds"

        if not os.path.exists(pdf_path):
            log = result.stdout[-3000:] if result.stdout else result.stderr[-3000:]
            return None, f"pdflatex failed:\n{log}"

        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()

        return pdf_bytes, None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ── Resume history route ─────────────────────────────────────────────────────

@app.route("/api/resume_history")
def resume_history():
    history = load_history()
    entries = [
        {"id": e["id"], "timestamp": e["timestamp"], "filename": e["filename"]}
        for e in history["entries"]
    ]
    return jsonify({"entries": entries})


# ── Projects CRUD routes ─────────────────────────────────────────────────────

@app.route("/api/projects")
def get_projects():
    return jsonify({"projects": load_projects()})


@app.route("/api/projects", methods=["POST"])
def manage_projects():
    data     = request.get_json()
    action   = data.get("action")
    projects = load_projects()

    if action == "add":
        name = data.get("name", "").strip()
        sort_date = data.get("sort_date", "").strip()
        if not name or not sort_date:
            return jsonify({"error": "name and sort_date required"}), 400
        proj = {
            "id":           str(uuid.uuid4())[:8],
            "name":         name,
            "sort_date":    sort_date,
            "date_display": data.get("date_display", "").strip(),
            "skills":       data.get("skills", []),
            "items":        data.get("items", []),
            "description":  data.get("description", "").strip(),
        }
        projects.append(proj)
        save_projects(projects)

    elif action == "update":
        pid = data.get("id")
        updates = {
            "name":         data.get("name", "").strip(),
            "sort_date":    data.get("sort_date", "").strip(),
            "date_display": data.get("date_display", "").strip(),
            "skills":       data.get("skills", []),
            "items":        data.get("items", []),
            "description":  data.get("description", "").strip(),
        }
        for i, p in enumerate(projects):
            if p["id"] == pid:
                projects[i] = {**p, **updates, "id": pid}
                break
        else:
            return jsonify({"error": "Project not found"}), 404
        save_projects(projects)

    elif action == "delete":
        pid = data.get("id")
        projects = [p for p in projects if p["id"] != pid]
        save_projects(projects)

    return jsonify({"projects": load_projects()})


# ── Cover Letter config routes ───────────────────────────────────────────────

@app.route("/api/cl/config")
def cl_config():
    models    = load_json(CL_MODELS_FILE,    {"models": DEFAULT_CL_MODELS})
    templates = load_json(CL_TEMPLATES_FILE, {"templates": []})
    prompts   = load_json(CL_PROMPTS_FILE,   {"prompts": []})
    return jsonify({
        "models":    models["models"],
        "templates": templates["templates"],
        "prompts":   prompts["prompts"],
    })


@app.route("/api/cl/models", methods=["POST"])
def cl_models():
    data  = request.get_json()
    action = data.get("action")
    store = load_json(CL_MODELS_FILE, {"models": list(DEFAULT_CL_MODELS)})

    if action == "add":
        model = data.get("model", "").strip()
        if not model:
            return jsonify({"error": "Model name required"}), 400
        if model not in store["models"]:
            store["models"].append(model)
            save_json(CL_MODELS_FILE, store)
    elif action == "remove":
        model = data.get("model", "").strip()
        if model in store["models"]:
            store["models"].remove(model)
            save_json(CL_MODELS_FILE, store)

    return jsonify({"models": store["models"]})


@app.route("/api/cl/templates", methods=["POST"])
def cl_templates():
    data   = request.get_json()
    action = data.get("action")
    store  = load_json(CL_TEMPLATES_FILE, {"templates": []})

    if action == "add":
        name  = data.get("name", "").strip()
        latex = data.get("latex", "").strip()
        if not name or not latex:
            return jsonify({"error": "Name and LaTeX required"}), 400
        store["templates"].append({"id": str(uuid.uuid4()), "name": name, "latex": latex})
        save_json(CL_TEMPLATES_FILE, store)
    elif action == "update":
        tid = data.get("id")
        for t in store["templates"]:
            if t["id"] == tid:
                if "name" in data:  t["name"]  = data["name"].strip()
                if "latex" in data: t["latex"] = data["latex"].strip()
                break
        save_json(CL_TEMPLATES_FILE, store)
    elif action == "delete":
        tid = data.get("id")
        store["templates"] = [t for t in store["templates"] if t["id"] != tid]
        save_json(CL_TEMPLATES_FILE, store)

    return jsonify({"templates": store["templates"]})


@app.route("/api/cl/prompts", methods=["POST"])
def cl_prompts():
    data   = request.get_json()
    action = data.get("action")
    store  = load_json(CL_PROMPTS_FILE, {"prompts": []})

    if action == "add":
        name    = data.get("name", "").strip()
        content = data.get("content", "").strip()
        if not name or not content:
            return jsonify({"error": "Name and content required"}), 400
        store["prompts"].append({"id": str(uuid.uuid4()), "name": name, "content": content})
        save_json(CL_PROMPTS_FILE, store)
    elif action == "update":
        pid = data.get("id")
        for p in store["prompts"]:
            if p["id"] == pid:
                if "name"    in data: p["name"]    = data["name"].strip()
                if "content" in data: p["content"] = data["content"].strip()
                break
        save_json(CL_PROMPTS_FILE, store)
    elif action == "delete":
        pid = data.get("id")
        store["prompts"] = [p for p in store["prompts"] if p["id"] != pid]
        save_json(CL_PROMPTS_FILE, store)

    return jsonify({"prompts": store["prompts"]})


@app.route("/api/experiences")
def get_experiences():
    return jsonify({"experiences": load_experiences()})


@app.route("/api/experiences", methods=["POST"])
def update_experience():
    data        = request.get_json()
    exp_id      = data.get("id", "").strip()
    description = data.get("description", "").strip()
    if not exp_id:
        return jsonify({"error": "id required"}), 400
    if not any(e["id"] == exp_id for e in EXPERIENCES):
        return jsonify({"error": "Experience not found"}), 404
    overrides = load_json(EXP_DESC_FILE, {})
    overrides[exp_id] = description
    save_json(EXP_DESC_FILE, overrides)
    return jsonify({"experiences": load_experiences()})


# ── Web search helper ────────────────────────────────────────────────────────

def execute_web_search(query: str, max_results: int = 5) -> str:
    if not _ddgs_available:
        return "Web search unavailable (duckduckgo-search not installed)."
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        if not results:
            return "No results found."
        parts = []
        for r in results:
            parts.append(
                f"Title: {r.get('title', '')}\n"
                f"URL: {r.get('href', '')}\n"
                f"Snippet: {r.get('body', '')}"
            )
        return "\n\n---\n\n".join(parts)
    except Exception as e:
        return f"Search error: {e}"


_WEB_SEARCH_TOOL = {
    "name": "web_search",
    "description": "Search the web for information about a company or topic.",
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The search query."}
        },
        "required": ["query"],
    },
}


def _api_call_with_retry(fn, retries=5):
    """Call fn(), retrying on overload (529) or rate limit (429) with appropriate backoff."""
    for attempt in range(retries):
        try:
            return fn()
        except anthropic.APIStatusError as e:
            if attempt < retries - 1:
                if e.status_code == 429:
                    time.sleep(60)   # per-minute rate limit — wait for window to reset
                elif e.status_code == 529:
                    time.sleep(2 ** attempt)
                else:
                    raise
            else:
                raise


def _run_tool_loop(api_key: str, model: str, messages: list) -> str:
    """Run the tool-use agentic loop and return the final text response."""
    client = anthropic.Anthropic(api_key=api_key)
    for _ in range(10):
        response = _api_call_with_retry(lambda: client.messages.create(
            model=model,
            max_tokens=4096,
            tools=[_WEB_SEARCH_TOOL],
            messages=messages,
        ))
        if response.stop_reason == "end_turn":
            return next((b.text for b in response.content if hasattr(b, "text")), "")
        if response.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type == "tool_use" and block.name == "web_search":
                    result = execute_web_search(block.input.get("query", ""))
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })
            if tool_results:
                messages.append({"role": "user", "content": tool_results})
            else:
                break
        else:
            # Unexpected stop reason (e.g. max_tokens) — return whatever text exists
            return next((b.text for b in response.content if hasattr(b, "text")), "")
    # Loop exhausted — return last response text if any
    return next((b.text for b in response.content if hasattr(b, "text")), "")


_WEB_SEARCH_TOOL_OPENAI = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "Search the web for information about a company or topic.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query."}
            },
            "required": ["query"],
        },
    },
}


def _api_call_with_retry_openai(fn, retries=5):
    """Retry OpenAI calls on rate limit or server errors."""
    for attempt in range(retries):
        try:
            return fn()
        except _openai_lib.RateLimitError:
            if attempt < retries - 1:
                time.sleep(60)
            else:
                raise
        except _openai_lib.APIStatusError as e:
            if attempt < retries - 1 and e.status_code >= 500:
                time.sleep(2 ** attempt)
            else:
                raise


def pdf_to_images_b64(pdf_bytes: bytes, dpi: int = 150) -> list:
    """Convert PDF pages to base64-encoded PNG images via pymupdf."""
    import fitz
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    images = []
    for page in doc:
        pix = page.get_pixmap(matrix=mat)
        images.append(base64.standard_b64encode(pix.tobytes("png")).decode("utf-8"))
    doc.close()
    return images


def pdf_to_text(pdf_bytes: bytes) -> str:
    """Extract plain text from a PDF via pypdf."""
    import io, pypdf
    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    return "\n\n".join(page.extract_text() or "" for page in reader.pages).strip()


def _openai_is_vision_model(model: str) -> bool:
    """gpt-* models support vision; o-series reasoning models are text-only."""
    return model.startswith("gpt-")


def _resume_blocks_openai(pdf_bytes: bytes, model: str) -> list:
    """Return OpenAI content blocks for the resume: images for vision models, text otherwise."""
    if _openai_is_vision_model(model):
        try:
            return [
                {"type": "image_url",
                 "image_url": {"url": f"data:image/png;base64,{img}", "detail": "high"}}
                for img in pdf_to_images_b64(pdf_bytes)
            ]
        except Exception:
            pass  # fall through to text extraction
    text = pdf_to_text(pdf_bytes)
    return [{"type": "text", "text": f"[Resume — extracted from PDF]\n{text}"}]


def _run_tool_loop_openai(api_key: str, model: str, content) -> str:
    """OpenAI tool-use loop with web search. content: str or list of content blocks."""
    client = _openai_lib.OpenAI(api_key=api_key)
    messages = [{"role": "user", "content": content}]
    for _ in range(10):
        response = _api_call_with_retry_openai(lambda: client.chat.completions.create(
            model=model,
            **_oai_max_tokens(model, 4096),
            tools=[_WEB_SEARCH_TOOL_OPENAI],
            tool_choice="auto",
            messages=messages,
        ))
        choice = response.choices[0]
        msg = choice.message
        if choice.finish_reason == "stop" or not msg.tool_calls:
            return msg.content or ""
        messages.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls
            ],
        })
        for tc in msg.tool_calls:
            if tc.function.name == "web_search":
                args = json.loads(tc.function.arguments)
                result = execute_web_search(args.get("query", ""))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
    return response.choices[0].message.content or ""


def _parse_json_response(text: str) -> dict:
    """Extract and parse the first balanced JSON object from text."""
    text = text.strip()
    # Strip markdown fences if present
    text = re.sub(r'^```[a-z]*\n?', '', text)
    text = re.sub(r'\n?```$', '', text).strip()
    # Direct parse
    try:
        return json.loads(text)
    except Exception:
        pass
    # Find first balanced JSON object (safer than greedy regex)
    start = text.find('{')
    if start != -1:
        depth = 0
        for i, c in enumerate(text[start:], start):
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except Exception:
                        break
    return {}


# ── Project recommendation ───────────────────────────────────────────────────

_RECOMMEND_PROMPT = (
    "You are a research assistant helping select the best resume projects for a job application.\n\n"
    "TASK 1 — COMPANY RESEARCH\n"
    "Use web_search to find specific information about the company in the job description below. "
    "Make 2–3 targeted searches. Focus on:\n"
    "- What the company does and its main strategy\n"
    "- The specific team or division named in the role\n"
    "- Recent news, products, or strategic moves (last 18 months preferred)\n"
    "- What distinguishes this firm from competitors\n\n"
    "TASK 2 — PROJECT RANKING\n"
    f"Select the {SELECTED_PROJECT_COUNT} best projects from the list below for this specific role. Score on:\n"
    "1. Direct relevance to the team's day-to-day work\n"
    "2. Recency\n"
    f"3. Together the {SELECTED_PROJECT_COUNT} projects should demonstrate breadth across relevant skill areas\n"
    "4. Quantified results preferred\n\n"
    "If 1 or 2 additional projects also fit well (different angle, strong complementarity), "
    "include them in the optional 'also_consider' field. Only add genuinely strong fits — omit the field if none qualify.\n\n"
    "AVAILABLE PROJECTS:\n"
    "<<PROJ_LIST>>\n\n"
    "Return ONLY a valid JSON object — no preamble, no markdown fences:\n"
    "{\n"
    '  "project_ids": ["id1", "id2"],\n'
    '  "also_consider": ["id4"],\n'
    '  "company_info": "3–5 sentences of specific, research-based facts about the company. '
    'Use concrete details (product names, strategy terms, recent news). No generic praise.",\n'
    f'  "rationale": "1–2 sentences explaining why these {SELECTED_PROJECT_COUNT} projects best fit this role."\n'
    "}\n\n"
    "JOB DESCRIPTION:\n"
    "<<JOB_DESC>>"
)


def research_and_recommend(api_key: str, model: str, job_desc: str) -> dict:
    """Research company and recommend the best projects for the resume."""
    projects  = load_projects()
    proj_list = "\n".join(
        f"  - id: {p['id']}\n    {p['name']}\n    {p.get('description','')}"
        for p in sorted(projects, key=lambda x: x["sort_date"], reverse=True)
    )
    prompt = (
        _RECOMMEND_PROMPT
        .replace("<<PROJ_LIST>>", proj_list)
        .replace("<<JOB_DESC>>", job_desc)
    )
    if _is_openai_model(model):
        text = _run_tool_loop_openai(api_key, model, prompt)
    else:
        messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]
        text = _run_tool_loop(api_key, model, messages)
    return _parse_json_response(text)


@app.route("/api/recommend_projects", methods=["POST"])
def recommend_projects():
    data           = request.get_json()
    api_key        = data.get("api_key", "").strip()
    openai_api_key = data.get("openai_api_key", "").strip()
    model          = (data.get("model_research") or data.get("model", "")).strip()
    job_desc       = data.get("job_description", "").strip()

    if not model or not job_desc:
        return jsonify({"error": "model and job_description required"}), 400

    if _is_openai_model(model):
        if not _openai_available:
            return jsonify({"error": "openai package not installed — run: pip install openai"}), 500
        if not openai_api_key:
            return jsonify({"error": "OpenAI API key required for GPT models"}), 400
        effective_key = openai_api_key
    else:
        if not api_key:
            return jsonify({"error": "Anthropic API key required"}), 400
        effective_key = api_key

    try:
        result = research_and_recommend(effective_key, model, job_desc)
    except Exception as e:
        if isinstance(e, anthropic.AuthenticationError) or type(e).__name__ == "AuthenticationError":
            return jsonify({"error": "Invalid API key"}), 401
        traceback.print_exc()
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 500

    if not result:
        return jsonify({"error": "No parseable JSON response from the model. Try again."}), 500

    # Build enriched recommended_projects list with names
    proj_map = {p["id"]: p for p in load_projects()}
    overall_rationale = result.get("rationale", "")
    recommended_projects = [
        {"id": pid, "name": proj_map[pid]["name"]}
        for pid in result.get("project_ids", [])
        if pid in proj_map
    ]
    also_consider = [
        {"id": pid, "name": proj_map[pid]["name"]}
        for pid in result.get("also_consider", [])
        if pid in proj_map
    ]

    if len(recommended_projects) < SELECTED_PROJECT_COUNT:
        bad_ids = result.get("project_ids", [])
        return jsonify({"error": f"Model returned fewer than {SELECTED_PROJECT_COUNT} recognized project IDs: {bad_ids}"}), 500

    recommended_projects = recommended_projects[:SELECTED_PROJECT_COUNT]

    return jsonify({
        "recommended_projects": recommended_projects,
        "also_consider":        also_consider,
        "company_info":         result.get("company_info", ""),
        "rationale":            overall_rationale,
    })


# ── Cover Letter: step-1 variants ────────────────────────────────────────────

_STEP1_PROMPT = (
    "You are a research assistant preparing a cover letter for a job candidate. "
    "Use the resume PDF and profile data provided by the user.\n\n"
    "TASK 1 — COMPANY RESEARCH\n"
    "Use web_search to find specific information about the company in the job description. "
    "Make 2–3 targeted searches focusing on: what the company does, the specific team named, "
    "recent news or strategic moves (last 18 months), what distinguishes this firm.\n"
    "Do NOT rely on generic industry facts.\n\n"
    "TASK 2 — ITEM SELECTION\n"
    "Look at the resume PDF. Select exactly 3 items (experiences or projects) visible in the "
    "resume that best match this role. Score on: relevance, recency, complementarity, "
    "quantified results. The 3 items should cover different skills or domains.\n\n"
    "AVAILABLE ITEMS (all experiences always appear; only the selected resume projects are shown — pick from "
    "those visible in the PDF):\n\n"
    "EXPERIENCES:\n"
    "<<EXP_LIST>>\n\n"
    "PROJECTS:\n"
    "<<PROJ_LIST>>\n\n"
    "Return ONLY a valid JSON object — no preamble, no markdown fences:\n"
    "{\n"
    '  "company_info": "3–5 sentences of specific, research-based facts. Concrete details only. '
    'No generic praise. Goes directly into P1 of the cover letter.",\n'
    '  "selected_items": ["item_id_1", "item_id_2", "item_id_3"],\n'
    '  "selection_rationale": "1–2 sentences explaining why these 3 items best match this role."\n'
    "}\n\n"
    "JOB DESCRIPTION:\n"
    "<<JOB_DESC>>"
)

_SELECT_ONLY_PROMPT = (
    "You are preparing a cover letter for a job candidate using the resume PDF and profile data provided by the user.\n\n"
    "Company research (already done — do NOT search the web):\n"
    "<<COMPANY_INFO>>\n\n"
    "Task: Look at the resume PDF. Select exactly 3 items (experiences or projects) visible in "
    "the resume that best match this role. Score on: relevance, recency, complementarity, "
    "quantified results. The 3 items should cover different skills or domains.\n\n"
    "AVAILABLE ITEMS (all experiences always appear; only the selected resume projects are shown — pick from those "
    "visible in the PDF):\n\n"
    "EXPERIENCES:\n"
    "<<EXP_LIST>>\n\n"
    "PROJECTS:\n"
    "<<PROJ_LIST>>\n\n"
    "Return ONLY a valid JSON object — no preamble, no markdown fences:\n"
    "{\n"
    '  "selected_items": ["item_id_1", "item_id_2", "item_id_3"],\n'
    '  "selection_rationale": "1–2 sentences explaining why these 3 items best match this role."\n'
    "}\n\n"
    "JOB DESCRIPTION:\n"
    "<<JOB_DESC>>"
)


def _build_items_lists():
    exp_list  = "\n".join(
        f"  - id: {e['id']}\n    {e['name']}\n    {e['description']}"
        for e in load_experiences()
    )
    projects  = load_projects()
    proj_list = "\n".join(
        f"  - id: {p['id']}\n    {p['name']}\n    {p.get('description','')}"
        for p in sorted(projects, key=lambda x: x["sort_date"], reverse=True)
    )
    return exp_list, proj_list


def research_and_select(api_key: str, model: str, job_desc: str, resume_b64: str) -> dict:
    """Step 1 (full): web research + CV item selection."""
    exp_list, proj_list = _build_items_lists()
    prompt = (
        _STEP1_PROMPT
        .replace("<<EXP_LIST>>", exp_list)
        .replace("<<PROJ_LIST>>", proj_list)
        .replace("<<JOB_DESC>>", job_desc)
    )
    if _is_openai_model(model):
        pdf_bytes = base64.standard_b64decode(resume_b64)
        content = [{"type": "text", "text": prompt}] + _resume_blocks_openai(pdf_bytes, model)
        text = _run_tool_loop_openai(api_key, model, content)
    else:
        messages = [{
            "role": "user",
            "content": [
                {
                    "type": "document",
                    "source": {"type": "base64", "media_type": "application/pdf", "data": resume_b64},
                    "title": "Resume",
                },
                {"type": "text", "text": prompt},
            ],
        }]
        text = _run_tool_loop(api_key, model, messages)
    return _parse_json_response(text)


def select_items_only(api_key: str, model: str, job_desc: str,
                      company_info: str, resume_b64: str) -> dict:
    """Step 1 (cached): skip web search, only select CV items using existing company_info."""
    exp_list, proj_list = _build_items_lists()
    prompt = (
        _SELECT_ONLY_PROMPT
        .replace("<<COMPANY_INFO>>", company_info)
        .replace("<<EXP_LIST>>", exp_list)
        .replace("<<PROJ_LIST>>", proj_list)
        .replace("<<JOB_DESC>>", job_desc)
    )
    if _is_openai_model(model):
        pdf_bytes = base64.standard_b64decode(resume_b64)
        oai_content = [{"type": "text", "text": prompt}] + _resume_blocks_openai(pdf_bytes, model)
        client = _openai_lib.OpenAI(api_key=api_key)
        response = _api_call_with_retry_openai(lambda: client.chat.completions.create(
            model=model, **_oai_max_tokens(model, 2048),
            messages=[{"role": "user", "content": oai_content}],
        ))
        text = response.choices[0].message.content or ""
    else:
        client = anthropic.Anthropic(api_key=api_key)
        msgs = [{
            "role": "user",
            "content": [
                {
                    "type": "document",
                    "source": {"type": "base64", "media_type": "application/pdf", "data": resume_b64},
                    "title": "Resume",
                },
                {"type": "text", "text": prompt},
            ],
        }]
        response = _api_call_with_retry(lambda: client.messages.create(
            model=model, max_tokens=2048, messages=msgs,
        ))
        text = next((b.text for b in response.content if hasattr(b, "text")), "")
    result = _parse_json_response(text)
    result["company_info"] = company_info
    return result


# ── Cover Letter generation routes ───────────────────────────────────────────

@app.route("/generate_cover_letter", methods=["POST"])
def generate_cover_letter():
    api_key              = request.form.get("api_key", "").strip()
    openai_api_key       = request.form.get("openai_api_key", "").strip()
    model_research       = (request.form.get("model_research") or request.form.get("model", "")).strip()
    model_write          = (request.form.get("model_write") or request.form.get("model", "")).strip()
    prompt_id            = request.form.get("prompt_id", "").strip()
    job_desc             = request.form.get("job_description", "").strip()
    cached_company_info  = request.form.get("cached_company_info", "").strip()
    candidate_note       = request.form.get("candidate_note", "").strip()
    resume_file          = request.files.get("resume")

    if not model_research:  return jsonify({"error": "Research model required"}), 400
    if not model_write:     return jsonify({"error": "Writing model required"}), 400
    if not job_desc:        return jsonify({"error": "Job description required"}), 400

    # Resolve the right API key per model
    research_key = openai_api_key if _is_openai_model(model_research) else api_key
    write_key    = openai_api_key if _is_openai_model(model_write)    else api_key

    if _is_openai_model(model_research) or _is_openai_model(model_write):
        if not _openai_available:
            return jsonify({"error": "openai package not installed — run: pip install openai"}), 500
    if not research_key:
        provider = "OpenAI" if _is_openai_model(model_research) else "Anthropic"
        return jsonify({"error": f"{provider} API key required for research model"}), 400
    if not write_key:
        provider = "OpenAI" if _is_openai_model(model_write) else "Anthropic"
        return jsonify({"error": f"{provider} API key required for writing model"}), 400

    prompts = load_json(CL_PROMPTS_FILE, {"prompts": []})["prompts"]

    prompt = next((p for p in prompts if p["id"] == prompt_id), None)
    if not prompt: return jsonify({"error": "Prompt not found"}), 400

    resume_id = request.form.get("resume_id", "").strip()
    if resume_id:
        pdf_path = os.path.join(HISTORY_DIR, f"{resume_id}.pdf")
        if not os.path.exists(pdf_path):
            return jsonify({"error": "Resume not found in history"}), 400
        with open(pdf_path, "rb") as f:
            resume_b64 = base64.standard_b64encode(f.read()).decode("utf-8")
    elif resume_file:
        resume_b64 = base64.standard_b64encode(resume_file.read()).decode("utf-8")
    else:
        return jsonify({"error": "Resume required (upload or select from history)"}), 400

    try:
        # ── Step 1: research/select (or use cached research) ─────────────
        if cached_company_info:
            step1 = select_items_only(research_key, model_research, job_desc, cached_company_info, resume_b64)
        else:
            step1 = research_and_select(research_key, model_research, job_desc, resume_b64)

        company_info = step1.get("company_info", "")
        selected_ids = step1.get("selected_items", [])
        rationale    = step1.get("selection_rationale", "")

        # Build detailed descriptions for selected items
        all_items = {e["id"]: e for e in load_experiences()}
        all_items.update({p["id"]: p for p in load_projects()})

        descriptions_text = "\n\n".join(
            f"### {all_items[i]['name']}\n{all_items[i].get('description','')}"
            for i in selected_ids if i in all_items
        )

        # ── Step 2: write the cover letter ───────────────────────────────
        system_content = (
            "Output ONLY the complete, valid LaTeX source code. "
            "Do not include markdown fences, explanations, or any text outside the LaTeX document."
        )

        prompt_text = prompt["content"]
        prompt_text = prompt_text.replace("{{COMPANY_RESEARCH}}", company_info or job_desc)
        prompt_text = prompt_text.replace("{{SELECTED_DESCRIPTIONS}}", descriptions_text)
        prompt_text = prompt_text.replace("{{JOB_DESCRIPTION}}", job_desc)
        if candidate_note:
            prompt_text += f"\n\nAn indication given by the candidate: {candidate_note}"

        if _is_openai_model(model_write):
            pdf_bytes   = base64.standard_b64decode(resume_b64)
            resume_blks = _resume_blocks_openai(pdf_bytes, model_write)
            parts = prompt_text.split("{{RESUME}}")
            if len(parts) == 1:
                oai_content = [{"type": "text", "text": prompt_text}] + resume_blks
            else:
                oai_content = []
                for i, part in enumerate(parts):
                    if part:
                        oai_content.append({"type": "text", "text": part})
                    if i < len(parts) - 1:
                        oai_content.extend(resume_blks)
            oai_client = _openai_lib.OpenAI(api_key=write_key)
            message = _api_call_with_retry_openai(lambda: oai_client.chat.completions.create(
                model=model_write,
                **_oai_max_tokens(model_write, 8192),
                messages=[
                    {"role": "system", "content": system_content},
                    {"role": "user",   "content": oai_content},
                ],
            ))
            raw = message.choices[0].message.content.strip()
        else:
            resume_doc = {
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": resume_b64},
                "title": "Resume",
            }
            parts = prompt_text.split("{{RESUME}}")
            if len(parts) == 1:
                user_content = [resume_doc, {"type": "text", "text": prompt_text}]
            else:
                user_content = []
                for i, part in enumerate(parts):
                    if part:
                        user_content.append({"type": "text", "text": part})
                    if i < len(parts) - 1:
                        user_content.append(resume_doc)
            client  = anthropic.Anthropic(api_key=write_key)
            message = _api_call_with_retry(lambda: client.messages.create(
                model=model_write,
                max_tokens=8192,
                system=system_content,
                messages=[{"role": "user", "content": user_content}],
            ))
            raw = message.content[0].text.strip()

        # Extract only the LaTeX document — discard any text added before/after
        m = re.search(r'(\\documentclass[\s\S]*?\\end\{document\})', raw)
        if m:
            latex_code = m.group(1).strip()
        else:
            latex_code = re.sub(r'^```[a-z]*\n?', '', raw)
            latex_code = re.sub(r'\n?```$', '', latex_code).strip()

    except Exception as e:
        if isinstance(e, anthropic.AuthenticationError) or type(e).__name__ == "AuthenticationError":
            return jsonify({"error": "Invalid API key"}), 401
        if isinstance(e, anthropic.BadRequestError):
            traceback.print_exc()
            return jsonify({"error": f"Bad request ({type(e).__name__}): {e}"}), 400
        traceback.print_exc()
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 500

    pdf_bytes, error = compile_latex(latex_code)
    if error:
        return jsonify({"error": f"LaTeX compilation failed: {error}", "latex": latex_code}), 422

    selected_names = [all_items[i]["name"] for i in selected_ids if i in all_items]
    pdf_b64 = base64.standard_b64encode(pdf_bytes).decode("utf-8")
    return jsonify({
        "latex": latex_code,
        "pdf_base64": pdf_b64,
        "research": {
            "company_info":        company_info,
            "selected_items":      selected_ids,
            "selected_item_names": selected_names,
            "selection_rationale": rationale,
            "used_cache":          bool(cached_company_info),
        },
    })


@app.route("/recompile_cover_letter", methods=["POST"])
def recompile_cover_letter():
    data       = request.get_json()
    latex_code = (data.get("latex") or "").strip()

    if not latex_code:
        return jsonify({"error": "LaTeX code required"}), 400

    pdf_bytes, error = compile_latex(latex_code)
    if error:
        return jsonify({"error": f"LaTeX compilation failed: {error}"}), 422

    pdf_b64 = base64.standard_b64encode(pdf_bytes).decode("utf-8")
    return jsonify({"pdf_base64": pdf_b64})


@app.route("/generate_app_answers", methods=["POST"])
def generate_app_answers():
    api_key             = request.form.get("api_key", "").strip()
    openai_api_key      = request.form.get("openai_api_key", "").strip()
    model_research      = (request.form.get("model_research") or "").strip()
    model_write         = (request.form.get("model_write") or "").strip()
    job_desc            = request.form.get("job_description", "").strip()
    questions           = request.form.get("questions", "").strip()
    cached_company_info = request.form.get("cached_company_info", "").strip()
    candidate_note      = request.form.get("candidate_note", "").strip()
    resume_file         = request.files.get("resume")

    if not model_research: return jsonify({"error": "Research model required"}), 400
    if not model_write:    return jsonify({"error": "Writing model required"}), 400
    if not job_desc:       return jsonify({"error": "Job description required"}), 400
    if not questions:      return jsonify({"error": "Questions required"}), 400

    research_key = openai_api_key if _is_openai_model(model_research) else api_key
    write_key    = openai_api_key if _is_openai_model(model_write)    else api_key

    if _is_openai_model(model_research) or _is_openai_model(model_write):
        if not _openai_available:
            return jsonify({"error": "openai package not installed — run: pip install openai"}), 500
    if not research_key:
        provider = "OpenAI" if _is_openai_model(model_research) else "Anthropic"
        return jsonify({"error": f"{provider} API key required for research model"}), 400
    if not write_key:
        provider = "OpenAI" if _is_openai_model(model_write) else "Anthropic"
        return jsonify({"error": f"{provider} API key required for writing model"}), 400

    resume_id = request.form.get("resume_id", "").strip()
    if resume_id:
        pdf_path = os.path.join(HISTORY_DIR, f"{resume_id}.pdf")
        if not os.path.exists(pdf_path):
            return jsonify({"error": "Resume not found in history"}), 400
        with open(pdf_path, "rb") as f:
            resume_b64 = base64.standard_b64encode(f.read()).decode("utf-8")
    elif resume_file:
        resume_b64 = base64.standard_b64encode(resume_file.read()).decode("utf-8")
    else:
        return jsonify({"error": "Resume required (upload or select from history)"}), 400

    try:
        # ── Step 1: research/select (or use cache) ───────────────────────
        if cached_company_info:
            step1 = select_items_only(research_key, model_research, job_desc, cached_company_info, resume_b64)
        else:
            step1 = research_and_select(research_key, model_research, job_desc, resume_b64)

        company_info = step1.get("company_info", "")
        selected_ids = step1.get("selected_items", [])
        rationale    = step1.get("selection_rationale", "")

        all_items = {e["id"]: e for e in load_experiences()}
        all_items.update({p["id"]: p for p in load_projects()})

        descriptions_text = "\n\n".join(
            f"### {all_items[i]['name']}\n{all_items[i].get('description', '')}"
            for i in selected_ids if i in all_items
        )

        # ── Step 2: answer the questions ─────────────────────────────────
        system_content = (
            "You are helping a job candidate answer application form questions for a specific role. "
            "Output only the answers, nothing else. "
            "For each question, reproduce the question verbatim as a header, then write the answer below it. "
            "Separate each Q&A block with a blank line and a line of dashes (---). "
            "Be specific, concise, and tailor every answer to the company and role."
        )

        prompt_text = (
            f"Company and role context:\n{company_info or job_desc}\n\n"
            f"Job Description:\n{job_desc}\n\n"
            f"Relevant experiences and projects from the candidate's background:\n{descriptions_text}\n\n"
            f"Application Questions:\n{questions}"
        )
        if candidate_note:
            prompt_text += f"\n\nNote from the candidate: {candidate_note}"

        if _is_openai_model(model_write):
            pdf_bytes   = base64.standard_b64decode(resume_b64)
            resume_blks = _resume_blocks_openai(pdf_bytes, model_write)
            oai_content = [{"type": "text", "text": prompt_text}] + resume_blks
            oai_client  = _openai_lib.OpenAI(api_key=write_key)
            message = _api_call_with_retry_openai(lambda: oai_client.chat.completions.create(
                model=model_write,
                **_oai_max_tokens(model_write, 4096),
                messages=[
                    {"role": "system", "content": system_content},
                    {"role": "user",   "content": oai_content},
                ],
            ))
            answers = message.choices[0].message.content.strip()
        else:
            resume_doc = {
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": resume_b64},
                "title": "Resume",
            }
            user_content = [resume_doc, {"type": "text", "text": prompt_text}]
            client  = anthropic.Anthropic(api_key=write_key)
            message = _api_call_with_retry(lambda: client.messages.create(
                model=model_write,
                max_tokens=4096,
                system=system_content,
                messages=[{"role": "user", "content": user_content}],
            ))
            answers = message.content[0].text.strip()

    except Exception as e:
        if isinstance(e, anthropic.AuthenticationError) or type(e).__name__ == "AuthenticationError":
            return jsonify({"error": "Invalid API key"}), 401
        traceback.print_exc()
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 500

    selected_names = [all_items[i]["name"] for i in selected_ids if i in all_items]
    return jsonify({
        "answers": answers,
        "research": {
            "company_info":        company_info,
            "selected_item_names": selected_names,
            "selection_rationale": rationale,
            "used_cache":          bool(cached_company_info),
        },
    })


@app.route("/api/default_resume_latex", methods=["GET"])
def get_default_resume_latex():
    tex_path = os.path.join(DATA_DIR, "default_resume.tex")
    with open(tex_path, encoding="utf-8") as f:
        return jsonify({"latex": f.read()})


@app.route("/api/default_resume_latex", methods=["POST"])
def save_default_resume_latex():
    data  = request.get_json()
    latex = data.get("latex", "")
    if not latex.strip():
        return jsonify({"error": "LaTeX content cannot be empty"}), 400
    tex_path = os.path.join(DATA_DIR, "default_resume.tex")
    with open(tex_path, "w", encoding="utf-8") as f:
        f.write(latex)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(debug=True, port=5001)
