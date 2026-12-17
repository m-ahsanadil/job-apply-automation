import logging

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},  # SQLite + FastAPI threads
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

logger = logging.getLogger("database")


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_columns() -> None:
    """Lightweight auto-migration: SQLAlchemy's create_all only creates missing
    TABLES, never adds columns to a table that already exists. There's no
    Alembic here (SQLite-only, single-user tool), so when a model gains a new
    column, add it to existing rows on startup instead of requiring a fresh DB
    (which would wipe real scraped-job data)."""
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue  # brand-new table — create_all already handled it
            existing = {col["name"] for col in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                col_type = column.type.compile(dialect=engine.dialect)
                conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {col_type}"))
                logger.info("Migrated: added column %s.%s", table.name, column.name)
