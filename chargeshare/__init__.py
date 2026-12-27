"""ChargeShare application factory."""
import os
from pathlib import Path

from flask import Flask, render_template
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from .extensions import db
from .helpers import load_current_user, register_template_helpers


def _normalise_mysql_url(raw):
    """Return a SQLAlchemy URL with provider-specific SSL flags translated.

    URLs copied from Prisma/TiDB/other dashboards often use ``mysql://`` and
    parameters such as ``?sslaccept=strict`` that PyMySQL does not understand.
    """
    url = make_url(raw)
    query = dict(url.query)
    changed = False

    for key in ("sslaccept",):
        if key in query:
            mode = str(query.pop(key)).lower()
            changed = True
            if mode in ("strict", "verify_identity", "verify-identity",
                        "verify_ca", "verify-ca", "require", "required"):
                if _wants_verify_flags(query):
                    query.setdefault("ssl_verify_cert", "true")
                    if mode in ("strict", "verify_identity", "verify-identity"):
                        query.setdefault("ssl_verify_identity", "true")

    for key in ("ssl-mode", "sslmode", "ssl_mode"):
        if key in query:
            mode = str(query.pop(key)).lower()
            changed = True
            if mode in ("required", "verify_ca", "verify-ca",
                        "verify_identity", "verify-identity"):
                if _wants_verify_flags(query):
                    query.setdefault("ssl_verify_cert", "true")
                    if mode in ("verify_identity", "verify-identity"):
                        query.setdefault("ssl_verify_identity", "true")

    # A CA bundle supplied through the environment is applied as connect_args
    # (see _engine_options); drop conflicting URL flags.
    if os.environ.get("MYSQL_SSL_CA"):
        for key in ("ssl_verify_cert", "ssl_verify_identity", "ssl_ca"):
            if key in query:
                query.pop(key)
                changed = True

    return url.set(query=query) if changed else url


def _wants_verify_flags(query):
    """Verification flags are only safe without an explicit CA/SSL setting."""
    return not os.environ.get("MYSQL_SSL_CA") and "ssl_ca" not in query and "ssl" not in query


def _normalise_postgres_url(raw):
    """Return a psycopg-3 SQLAlchemy URL for hosted PostgreSQL (Neon, Supabase...).

    Dialect names are unified to ``postgresql+psycopg`` since that is the driver
    installed with the app, and Prisma/ORM-only query parameters that libpq
    rejects are dropped. Standard libpq parameters such as ``sslmode`` are kept.
    """
    if raw.startswith("postgres://"):
        raw = "postgresql+psycopg://" + raw[len("postgres://"):]
    elif raw.startswith("postgresql://"):
        raw = "postgresql+psycopg://" + raw[len("postgresql://"):]
    elif raw.startswith("postgresql+psycopg2://"):
        raw = "postgresql+psycopg://" + raw[len("postgresql+psycopg2://"):]

    url = make_url(raw)
    query = dict(url.query)
    changed = False
    for key in ("pgbouncer", "connection_limit", "pool_timeout", "schema"):
        if key in query:
            query.pop(key)
            changed = True
    return url.set(query=query) if changed else url


def _resolve_database_uri(instance_path, on_vercel):
    """Pick the database: DATABASE_URL/POSTGRES_URL, then Vercel TiDB env vars, then SQLite."""
    raw = (os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or "").strip()
    if raw:
        # Be forgiving if someone pastes a legacy MySQL URL without a driver.
        if raw.startswith("mysql://"):
            raw = "mysql+pymysql://" + raw[len("mysql://"):]
        if raw.startswith("mysql+pymysql://"):
            return _normalise_mysql_url(raw)
        if raw.startswith(("postgres://", "postgresql://", "postgresql+psycopg2://",
                            "postgresql+psycopg://")):
            return _normalise_postgres_url(raw)
        return raw

    # The TiDB Cloud integration on the Vercel Marketplace sets these variables.
    tidb_host = (os.environ.get("TIDB_HOST") or "").strip()
    if tidb_host:
        try:
            port = int(os.environ.get("TIDB_PORT") or 4000)
        except ValueError:
            port = 4000
        query = {"charset": "utf8mb4"}
        if not os.environ.get("MYSQL_SSL_CA"):
            query["ssl_verify_cert"] = "true"
            query["ssl_verify_identity"] = "true"
        return URL.create(
            "mysql+pymysql",
            username=os.environ.get("TIDB_USER"),
            password=os.environ.get("TIDB_PASSWORD"),
            host=tidb_host,
            port=port,
            database=os.environ.get("TIDB_DATABASE"),
            query=query,
        )

    if on_vercel:
        # Serverless filesystems are read-only and temporary. This keeps a fresh
        # deployment usable as a demo, but the data is lost when the instance recycles.
        return "sqlite:////tmp/chargeshare.db"
    return f"sqlite:///{(instance_path / 'chargeshare.db').as_posix()}"


def _engine_options(database_uri):
    """Pool settings tuned for serverless functions talking to hosted databases."""
    try:
        url = make_url(database_uri)
    except Exception:
        return {}
    backend = url.get_backend_name()
    if backend not in ("mysql", "postgresql"):
        return {}

    if backend == "postgresql":
        # prepare_threshold=None avoids prepared-statement issues behind
        # transaction-mode poolers (Neon, Supabase, PgBouncer).
        connect_args = {"connect_timeout": 10, "prepare_threshold": None}
    else:
        connect_args = {"connect_timeout": 10, "charset": "utf8mb4"}
        ssl_ca = (os.environ.get("MYSQL_SSL_CA") or "").strip()
        has_ssl_flags = any(
            key in url.query
            for key in ("ssl_verify_cert", "ssl_verify_identity", "ssl_ca", "ssl")
        )
        if ssl_ca and not has_ssl_flags:
            connect_args["ssl"] = {"ca": ssl_ca, "check_hostname": True}

    return {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "pool_size": 2,
        "max_overflow": 3,
        "pool_timeout": 10,
        "connect_args": connect_args,
    }


def create_app(test_config=None):
    project_root = Path(__file__).resolve().parent.parent
    on_vercel = bool(os.environ.get("VERCEL"))
    if on_vercel:
        default_instance = "/tmp/chargeshare-instance"
    else:
        default_instance = project_root / "instance"
    instance_path = Path(os.environ.get("CHARGESHARE_INSTANCE_DIR") or default_instance)
    instance_path.mkdir(parents=True, exist_ok=True)

    app = Flask(
        __name__,
        instance_path=str(instance_path),
        instance_relative_config=True,
        template_folder=str(project_root / "templates"),
        # Static assets live in public/static so Vercel's CDN serves them from
        # /static/...; locally Flask serves the same folder.
        static_folder=str(project_root / "public" / "static"),
    )

    database_url = _resolve_database_uri(instance_path, on_vercel)
    vercel_env = os.environ.get("VERCEL_ENV", "")
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "chargeshare-dev-secret-change-me"),
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS=_engine_options(database_url),
        AUTO_SEED=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=vercel_env in ("production", "preview"),
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
        if (
            "SQLALCHEMY_DATABASE_URI" in test_config
            and "SQLALCHEMY_ENGINE_OPTIONS" not in test_config
        ):
            app.config["SQLALCHEMY_ENGINE_OPTIONS"] = _engine_options(
                app.config["SQLALCHEMY_DATABASE_URI"]
            )

    db.init_app(app)
    register_template_helpers(app)
    app.before_request(load_current_user)

    from .admin import bp as admin_bp
    from .auth import bp as auth_bp
    from .bookings import bp as bookings_bp
    from .main import bp as main_bp
    from .owner import bp as owner_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(bookings_bp)
    app.register_blueprint(owner_bp)
    app.register_blueprint(admin_bp)

    @app.errorhandler(403)
    def forbidden(error):
        return (
            render_template(
                "errors/error.html",
                code=403,
                title="Access denied",
                message="You do not have permission to open this page with your account role.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(error):
        return (
            render_template(
                "errors/error.html",
                code=404,
                title="Page not found",
                message="The page you are looking for does not exist or may have been moved.",
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        return (
            render_template(
                "errors/error.html",
                code=500,
                title="Something went wrong",
                message="An unexpected error occurred on our side. Please try again.",
            ),
            500,
        )

    @app.errorhandler(HTTPException)
    def http_exception(error):
        if error.code == 404:
            return not_found(error)
        if error.code == 403:
            return forbidden(error)
        return error

    @app.cli.command("seed")
    def seed_command():
        """Insert demo data into an empty database."""
        from .seed import seed_database

        created = seed_database()
        print("Demo data seeded." if created else "Database already has users; nothing to seed.")

    @app.cli.command("reset-db")
    def reset_db_command():
        """Drop all tables and recreate them with fresh demo data."""
        from .seed import seed_database

        db.drop_all()
        db.create_all()
        seed_database()
        print("Database reset with fresh demo data.")

    if on_vercel and str(database_url).startswith("sqlite:"):
        app.logger.warning(
            "ChargeShare: no DATABASE_URL or TIDB_* variables found on Vercel; "
            "using temporary SQLite in /tmp (data will not persist)."
        )

    with app.app_context():
        db.create_all()
        if app.config.get("AUTO_SEED", True):
            from .seed import seed_database

            try:
                seed_database()
            except IntegrityError:
                # Two cold-start instances raced to seed the same hosted database.
                db.session.rollback()

    return app
