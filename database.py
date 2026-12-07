import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
