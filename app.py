import os
import json
from pathlib import Path
from functools import wraps

from flask import Flask, request, jsonify, session, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import text

BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if os.getenv("RENDER") and not DATABASE_URL:
    raise RuntimeError("DATABASE_URL é obrigatória no Render. Configure a conexão do Neon.")
if os.getenv("RENDER") and not os.getenv("SECRET_KEY"):
    raise RuntimeError("SECRET_KEY é obrigatória no Render.")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "CHANGE-ME-IN-RENDER-SECRET-KEY"),
    SQLALCHEMY_DATABASE_URI=DATABASE_URL or "sqlite:///geoagreste_dev.db",
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.getenv("RENDER")),
    PERMANENT_SESSION_LIFETIME=__import__("datetime").timedelta(days=14),
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
)
db = SQLAlchemy(app)

class AppState(db.Model):
    __tablename__ = "geoagreste_app_state"
    id = db.Column(db.Integer, primary_key=True)
    state = db.Column(JSONB().with_variant(db.JSON, "sqlite"), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), server_default=db.func.now(), onupdate=db.func.now())


class ActivitiesState(db.Model):
    __tablename__ = "geoagreste_activities_state"
    id = db.Column(db.Integer, primary_key=True)
    tasks = db.Column(JSONB().with_variant(db.JSON, "sqlite"), nullable=False, default=list)
    updated_at = db.Column(db.DateTime(timezone=True), server_default=db.func.now(), onupdate=db.func.now())

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("authenticated"):
            return jsonify({"error": "Autenticação necessária."}), 401
        return fn(*args, **kwargs)
    return wrapper

def load_seed():
    seed_path = BASE_DIR / "seed.json"
    if seed_path.exists():
        with seed_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {"projetos": [], "financeiro": [], "tarefas": [], "crm": [], "cnpj": []}

with app.app_context():
    if not DATABASE_URL:
        app.logger.warning("DATABASE_URL não configurada; usando SQLite local apenas para desenvolvimento.")
    db.create_all()
    if db.session.get(AppState, 1) is None:
        db.session.add(AppState(id=1, state=load_seed()))
        db.session.commit()

@app.get("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")

@app.get("/<path:filename>")
def static_files(filename):
    # Only serve files from the deployed project directory.
    path = (BASE_DIR / filename).resolve()
    if BASE_DIR.resolve() not in path.parents and path != BASE_DIR.resolve():
        return "Forbidden", 403
    if path.is_file():
        return send_from_directory(path.parent, path.name)
    return "Not found", 404

@app.get("/healthz")
def healthz():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"})
    except Exception as exc:
        db.session.rollback()
        app.logger.exception("Health check database error")
        return jsonify({"status": "error", "database": "unavailable", "detail": str(exc)}), 503

@app.post("/api/login")
def api_login():
    payload = request.get_json(silent=True) or {}
    username = os.getenv("APP_USERNAME", "")
    password = os.getenv("APP_PASSWORD", "")
    if not username or not password:
        return jsonify({"error": "Configure APP_USERNAME e APP_PASSWORD no Render."}), 503
    if payload.get("username") != username or payload.get("password") != password:
        return jsonify({"error": "Credenciais inválidas."}), 401
    session.clear()
    session["authenticated"] = True
    session.permanent = True
    return jsonify({"authenticated": True})

@app.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify({"authenticated": False})

@app.get("/api/session")
def api_session():
    return jsonify({"authenticated": bool(session.get("authenticated"))})

@app.get("/api/state")
@login_required
def get_state():
    row = db.session.get(AppState, 1)
    return jsonify(row.state if row else load_seed())

@app.get("/api/activities")
@login_required
def get_activities():
    row = db.session.get(ActivitiesState, 1)
    return jsonify(row.tasks if row else [])


@app.get("/api/activities/summary")
@login_required
def activities_summary():
    row = db.session.get(ActivitiesState, 1)
    tasks = row.tasks if row and isinstance(row.tasks, list) else []
    return jsonify({
        "total": len(tasks),
        "a_ressarcir": sum(1 for task in tasks if isinstance(task, dict) and task.get("situacao") == "a_ressarcir"),
    })


@app.put("/api/activities")
@login_required
def put_activities():
    tasks = request.get_json(silent=True)
    if not isinstance(tasks, list):
        return jsonify({"error": "O corpo deve ser uma lista de tarefas."}), 400
    row = db.session.get(ActivitiesState, 1)
    if row is None:
        row = ActivitiesState(id=1, tasks=tasks)
        db.session.add(row)
    else:
        row.tasks = tasks
    db.session.commit()
    return jsonify({"saved": True, "count": len(tasks)})


@app.put("/api/state")
@login_required
def put_state():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "O corpo deve ser um objeto JSON."}), 400
    allowed = {"projetos", "financeiro", "tarefas", "crm", "cnpj"}
    clean = {}
    for key in allowed:
        value = payload.get(key, [])
        if not isinstance(value, list):
            return jsonify({"error": f"A coleção {key} deve ser uma lista."}), 400
        clean[key] = value
    row = db.session.get(AppState, 1)
    if row is None:
        row = AppState(id=1, state=clean)
        db.session.add(row)
    else:
        row.state = clean
    db.session.commit()
    return jsonify({"saved": True, "collections": {k: len(v) for k, v in clean.items()}})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
