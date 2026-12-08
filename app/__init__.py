"""Flask application factory: DB session per request, role-based login,
and a panel that shows the SQL the ORM generated for each page (for the demo)."""
from __future__ import annotations

import os
import secrets
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, flash, g, has_request_context, redirect, render_template,
                   request, session, url_for)
from sqlalchemy import event

from models import SessionLocal, engine

from .services.common import AccessDenied, BusinessRuleError

# SQL captured during a POST is kept here until the page it redirects to renders.
_PENDING_SQL: dict[str, list[str]] = {}


def _inline(statement: str, params) -> str:
    """Substitute bound parameters so the SQL panel shows readable statements."""
    if isinstance(params, dict) and params:
        try:
            return statement % {k: ("NULL" if v is None else repr(v) if isinstance(v, str)
                                    else str(v)) for k, v in params.items()}
        except (KeyError, TypeError, ValueError):
            pass
    return statement


@event.listens_for(engine, "before_cursor_execute")
def _capture_sql(conn, cursor, statement, parameters, context, executemany):
    if has_request_context() and hasattr(g, "sql_log"):
        if isinstance(parameters, (list, tuple)) and parameters and executemany:
            g.sql_log.extend(_inline(statement, p) for p in parameters)
        else:
            g.sql_log.append(_inline(statement, parameters))


def get_db():
    if "db" not in g:
        g.db = SessionLocal()
    return g.db


def role_required(role: str):
    """Route decorator enforcing the member / trainer / admin boundary."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if session.get("role") != role:
                flash(f"Please log in as a {role} to view that page.", "error")
                return redirect(url_for("auth.login"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def current_user_id() -> int:
    return session["user_id"]


def create_app() -> Flask:
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "comp3005-demo-secret")

    from .routes.admin import bp as admin_bp
    from .routes.auth import bp as auth_bp
    from .routes.member import bp as member_bp
    from .routes.trainer import bp as trainer_bp

    for bp in (auth_bp, member_bp, trainer_bp, admin_bp):
        app.register_blueprint(bp)

    @app.before_request
    def _start():
        g.sql_log = []
        session.setdefault("sql_key", secrets.token_hex(8))

    @app.after_request
    def _stash(response):
        if response.status_code in (301, 302, 303) and getattr(g, "sql_log", None):
            _PENDING_SQL[session["sql_key"]] = list(g.sql_log)
        return response

    @app.teardown_appcontext
    def _close(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.context_processor
    def _inject():
        def sql_panel():
            previous = _PENDING_SQL.pop(session.get("sql_key"), [])
            return {"previous": previous, "current": list(getattr(g, "sql_log", []))}
        return {"sql_panel": sql_panel, "now": datetime.now, "role": session.get("role"),
                "user_name": session.get("name")}

    @app.errorhandler(AccessDenied)
    def _denied(err):
        return render_template("error.html", title="Access denied", message=str(err)), 403

    @app.errorhandler(BusinessRuleError)
    def _rule(err):
        flash(str(err), "error")
        return redirect(request.referrer or url_for("auth.login"))

    @app.errorhandler(404)
    def _missing(_err):
        return render_template("error.html", title="Not found",
                               message="That page doesn't exist."), 404

    @app.template_filter("money")
    def money(value):
        return f"${value:,.2f}"

    @app.template_filter("dt")
    def dt(value, fmt="%a %b %d, %H:%M"):
        return value.strftime(fmt) if value else "-"

    @app.template_filter("label")
    def label(value):
        text = str(value).replace("_", " ").capitalize() if value else ""
        return text.replace("Pt ", "PT ")

    return app
