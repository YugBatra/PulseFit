from flask import Flask, g

from models import SessionLocal

app = Flask(__name__)
app.secret_key = "comp3005-project-secret"


def get_db():
    # one database session per request (closed at the end of the request)
    if "db" not in g:
        g.db = SessionLocal()
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# small formatting functions used in the templates
def format_datetime(value, fmt="%a %b %d, %H:%M"):
    if value is None:
        return "-"
    return value.strftime(fmt)


def format_money(value):
    return "${:,.2f}".format(value)


def format_label(value):
    if not value:
        return ""
    text = str(value).replace("_", " ")
    text = text[0].upper() + text[1:]
    return text.replace("Pt ", "PT ")


app.jinja_env.filters["dt"] = format_datetime
app.jinja_env.filters["money"] = format_money
app.jinja_env.filters["label"] = format_label


# the routes for each role are in their own file
from app.auth_routes import auth_bp
from app.member_routes import member_bp
from app.trainer_routes import trainer_bp
from app.admin_routes import admin_bp

app.register_blueprint(auth_bp)
app.register_blueprint(member_bp)
app.register_blueprint(trainer_bp)
app.register_blueprint(admin_bp)
