"""Database engine, session factory, and Base class for SQLAlchemy models."""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

db_url = settings.sqlalchemy_database_url
is_sqlite = db_url.startswith("sqlite")

# SQLite needs check_same_thread=False because FastAPI handles requests across threads.
# PostgreSQL does not accept this argument, so we only pass it for SQLite.
connect_args = {"check_same_thread": False} if is_sqlite else {}

engine = create_engine(
    db_url,
    connect_args=connect_args,
    # pool_pre_ping checks if a pooled DB connection is still alive before using it
    pool_pre_ping=True,
)

# SQLite disables foreign key constraints by default; turn them on per connection
# so ON DELETE CASCADE and invalid foreign key checks behave like PostgreSQL.
if is_sqlite:

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class that all SQLAlchemy table models inherit from."""

    pass


def get_db():
    """FastAPI dependency that yields a DB session and closes it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
