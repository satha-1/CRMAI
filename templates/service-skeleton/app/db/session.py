
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings


# Create the database engine using the configured database URL
engine = create_engine(
    get_settings().database_url,
    pool_pre_ping=True
)

# Create database sessions for application operations
SessionLocal = sessionmaker(
    bind=engine,
    expire_on_commit=False
)
