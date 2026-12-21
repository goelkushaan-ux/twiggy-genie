import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase

# Read backend/.env so DATABASE_URL never has to be written in code.
load_dotenv()

url = os.environ["DATABASE_URL"]
# Neon gives "postgresql://"; SQLAlchemy needs to be told to use the psycopg 3 driver.
url = url.replace("postgresql://", "postgresql+psycopg://", 1)

# pool_pre_ping checks a connection is alive before using it (Neon sleeps when idle).
engine = create_engine(url, pool_pre_ping=True)


class Base(DeclarativeBase):
    """Every table class inherits from this."""
