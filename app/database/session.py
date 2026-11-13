"""SQLAlchemy engine and session management with connection pool reuse."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import RLock

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_ENGINE_CACHE: dict[str, Engine] = {}
_FACTORY_CACHE: dict[str, sessionmaker[Session]] = {}
_CACHE_LOCK = RLock()


def get_database_engine(database_url: str | None = None) -> Engine:
    """Return a shared singleton engine per database URL."""
    url = database_url or get_settings().require_database_url()
    with _CACHE_LOCK:
        if url not in _ENGINE_CACHE:
            _ENGINE_CACHE[url] = create_engine(
                url,
                pool_pre_ping=True,
                pool_recycle=300,
            )
        return _ENGINE_CACHE[url]


def create_database_engine(database_url: str | None = None) -> Engine:
    """Compatibility alias returning the shared engine."""
    return get_database_engine(database_url)


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return a shared session factory per database URL."""
    url = database_url or get_settings().require_database_url()
    with _CACHE_LOCK:
        if url not in _FACTORY_CACHE:
            engine = get_database_engine(url)
            _FACTORY_CACHE[url] = sessionmaker(
                bind=engine,
                autoflush=False,
                expire_on_commit=False,
            )
        return _FACTORY_CACHE[url]


def create_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Compatibility alias returning the shared session factory."""
    return get_session_factory(database_url)


def dispose_engines() -> None:
    """Dispose all cached engines cleanly."""
    with _CACHE_LOCK:
        for engine in _ENGINE_CACHE.values():
            engine.dispose()
        _ENGINE_CACHE.clear()
        _FACTORY_CACHE.clear()


@contextmanager
def session_scope(
    database_url: str | None = None,
    max_retries: int = 3,
) -> Iterator[Session]:
    """Yield a transactional session with automatic retry on transient connection/DNS failures."""
    import time
    last_exc = None
    session = None
    for attempt in range(max_retries):
        try:
            session = get_session_factory(database_url)()
            session.connection()
            break
        except Exception as exc:
            last_exc = exc
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass
                session = None
            if attempt < max_retries - 1:
                time.sleep(1.0 * (attempt + 1))
            else:
                raise last_exc

    assert session is not None
    try:
        yield session
        session.commit()
    except Exception:
        try:
            session.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            session.close()
        except Exception:
            pass
