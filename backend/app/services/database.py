import threading
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import BACKEND_DIR, DATABASE_URL


class Base(DeclarativeBase):
    pass


_engines: dict[str, Engine] = {}
_schema_lock = threading.Lock()
_schema_ready: set[str] = set()


def sqlite_url(path: Path) -> str:
    return f"sqlite:///{Path(path).as_posix()}"


def get_engine(url: str) -> Engine:
    if url not in _engines:
        kwargs: dict = {"future": True, "pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            event.listen(engine, "connect", _apply_sqlite_pragmas)
        _engines[url] = engine
    return _engines[url]


def _apply_sqlite_pragmas(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def ensure_schema(url: str) -> None:
    with _schema_lock:
        if url in _schema_ready:
            return
        _run_migrations(url)
        _schema_ready.add(url)


def _run_migrations(url: str) -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")


def make_session_factory(url: str) -> sessionmaker:
    engine = get_engine(url)
    ensure_schema(url)
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def resolve_url(db_path: Path | None) -> str:
    return sqlite_url(db_path) if db_path else DATABASE_URL
