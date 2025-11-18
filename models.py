# models.py
from sqlalchemy import Column, Integer, String, DateTime
from datetime import datetime

from db import Base

class Movie(Base):
    __tablename__ = "movies"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False, index=True)
    poster_url = Column(String, nullable=True)
    status = Column(String, default="wish")  
    type = Column(String, default="movie")
    added_at = Column(DateTime, default=datetime.utcnow)
