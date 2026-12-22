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
    version = db.Column(db.Integer, nullable=False, default=1)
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
    columns = {column["name"] for column in db.inspect(db.engine).get_columns("geoagreste_app_state")}
    if "version" not in columns:
        db.session.execute(text("ALTER TABLE geoagreste_app_state ADD COLUMN version INTEGER NOT NULL DEFAULT 1"))
        db.session.commit()
    if db.session.get(AppState, 1) is None:
        db.session.add(AppState(id=1, state=load_seed(), version=1))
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
    if row is None:
        return jsonify({"error": "Estado do aplicativo não inicializado."}), 503
    response = jsonify(row.state)
    response.headers["X-State-Version"] = str(row.version)
    response.headers["Cache-Control"] = "no-store"
    return response

@app.get("/api/activities")
@login_required
def get_activities():
    row = db.session.get(ActivitiesState, 1)
    return jsonify(row.tasks if row else [])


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
    raw_version = request.headers.get("If-Match")
    try:
        expected_version = int(raw_version.strip('"')) if raw_version else None
    except (TypeError, ValueError):
        expected_version = None
    if expected_version is None or expected_version < 1:
        return jsonify({"error": "Versão ausente ou inválida. Recarregue os dados antes de salvar."}), 428

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "O corpo deve ser um objeto JSON."}), 400

    allowed = {"projetos", "financeiro", "tarefas", "crm", "cnpj"}
    if set(payload.keys()) != allowed:
        return jsonify({"error": "Estado incompleto. Nenhuma gravação foi realizada.",
                        "required_collections": sorted(allowed)}), 400

    clean = {}
    for key in allowed:
        value = payload[key]
        if not isinstance(value, list):
            return jsonify({"error": f"A coleção {key} deve ser uma lista."}), 400
        clean[key] = value

    try:
        row = db.session.query(AppState).filter_by(id=1).with_for_update().one_or_none()
        if row is None:
            db.session.rollback()
            return jsonify({"error": "Estado do aplicativo não inicializado."}), 503
        if row.version != expected_version:
            current_version = row.version
            db.session.rollback()
            return jsonify({
                "error": "Os dados foram atualizados em outra sessão. Recarregue antes de salvar.",
                "conflict": True,
                "current_version": current_version
            }), 409

        row.state = clean
        row.version += 1
        new_version = row.version
        db.session.commit()
        response = jsonify({"saved": True, "version": new_version,
                            "collections": {k: len(v) for k, v in clean.items()}})
        response.headers["X-State-Version"] = str(new_version)
        return response
    except Exception:
        db.session.rollback()
        app.logger.exception("Erro ao gravar estado no banco")
        return jsonify({"error": "Falha ao gravar os dados no banco."}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
