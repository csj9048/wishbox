# main.py
from fastapi import FastAPI, Depends, HTTPException
from urllib.parse import quote
from pydantic import BaseModel
from typing import List, Optional
from sqlalchemy.orm import Session
from datetime import datetime
from fastapi.templating import Jinja2Templates
from fastapi import Request
from db import SessionLocal, engine, Base
from models import Movie

import requests

TMDB_API_KEY = "dd3c1816efc8d5f83356352622b10e5f"

app = FastAPI()
templates = Jinja2Templates(directory="templates")


# --- DB 초기화: 반드시 Movie import 후에 실행돼야 함 ---
Base.metadata.create_all(bind=engine)


# --- DB 세션 의존성 ---

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# --- Pydantic 스키마 ---

class MovieCreate(BaseModel):
    title: str
    poster_url: Optional[str] = None
    status: Optional[str] = "wish"
    type : Optional[str] = "movie"

class MovieRead(BaseModel):
    id: int
    title: str
    poster_url: Optional[str] = None
    status : str
    type: str
    added_at: datetime
    
    class Config:
        # pydantic v1 스타일 (v2에서도 호환 모드면 작동)
        from_attributes = True

class SearchMovieResult(BaseModel):
    title: str
    overview: Optional[str] = None
    release_date: Optional[str] = None
    poster_url: Optional[str] = None   


# --- health 체크 ---

@app.get("/health")
def health_check():
    return {"status": "ok"}


# --- movies API ---

# 1) 영화 위시 등록
@app.post("/movies", response_model=MovieRead)
def create_movie(movie: MovieCreate, db: Session = Depends(get_db)):
    status = movie.status or "wish"
    content_type = movie.type or "movie"
    #방어적으로 허용된 값만 받도록
    if status not in ("wish","done"):
        status = "wish"
    
    if content_type not in ("movie", "tv", "book"):
        content_type = "movie"
    
    db_movie = Movie(
        title=movie.title,
        poster_url=movie.poster_url,
        status=status,
        type=content_type
    )
    db.add(db_movie)
    db.commit()
    db.refresh(db_movie)
    return db_movie


# 2) 영화 위시 리스트 전체 조회
@app.get("/movies", response_model=List[MovieRead])
def read_movies(db: Session = Depends(get_db)):
    movies = db.query(Movie).order_by(Movie.id.desc()).all()
    return movies


# 3) 특정 영화 삭제
@app.delete("/movies/{movie_id}")
def delete_movie(movie_id: int, db: Session = Depends(get_db)):
    movie = db.query(Movie).filter(Movie.id == movie_id).first()
    if not movie:
        raise HTTPException(status_code=404, detail="Movie not found")
    db.delete(movie)
    db.commit()
    return {"message": "Movie deleted"}

@app.get("/")
def root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

# --- TMDB 검색 함수 ---

def tmdb_search_movies(query: str):
    if not query:
        return []

    url = "https://api.themoviedb.org/3/search/movie"
    params = {
        "api_key": TMDB_API_KEY,
        "query": query,
        "language": "ko-KR",   # 한국어 우선 (없으면 영어로 옴)
        "include_adult": "false",
        "page": 1,
    }
    res = requests.get(url, params=params)
    res.raise_for_status()
    data = res.json()
    return data.get("results", [])


# --- 검색 엔드포인트 ---

@app.get("/search/movies", response_model=List[SearchMovieResult])
def search_movies(query: str):
    results = tmdb_search_movies(query)
    # 상위 10개만, 필요한 필드만 추출
    trimmed = []
    for item in results[:10]:
        poster_path = item.get("poster_path")
        if poster_path:
            poster_url = f"https://image.tmdb.org/t/p/w342{poster_path}"
        else:
            poster_url = None

        trimmed.append(
            SearchMovieResult(
                title=item.get("title") or "",
                overview=item.get("overview"),
                release_date=item.get("release_date"),
                poster_url=poster_url,
            )
        )
    return trimmed
    
@app.get("/search/tv")
def search_tv(query: str):
    import requests
    import os

    url = "https://api.themoviedb.org/3/search/multi"
    params = {
        "api_key": TMDB_API_KEY,
        "query": query,
        "language": "ko-KR"
    }

    response = requests.get(url, params=params)
    data = response.json()

    results = data.get("results", [])

    normalized = []
    for item in results:
        # ⭐ TV만 필터링 (가장 중요한 부분!)
        if item.get("media_type") != "tv":
            continue

        normalized.append({
            "title": item.get("name"),
            "overview": item.get("overview"),
            "release_date": item.get("first_air_date"),
            "poster_url": f"https://image.tmdb.org/t/p/w500{item.get('poster_path')}" if item.get("poster_path") else None
        })

    return normalized

@app.get("/search/books")
def search_books(query: str):
    import requests

    # Kakao REST API Key 직접 지정
    KAKAO_API_KEY = "5698f191458af31ce10876139e14c3b8"

    url = "https://dapi.kakao.com/v3/search/book"
    headers = {
        "Authorization": f"KakaoAK {KAKAO_API_KEY}"
    }
    params = {
        "query": query,
        "size": 20,  # 한 번에 20개까지
        "target": "title"  # 제목 기반 검색 → 정확도 가장 안정적
    }

    resp = requests.get(url, headers=headers, params=params)
    data = resp.json()
    docs = data.get("documents", [])

    normalized = []
    for item in docs:
        normalized.append({
            "title": item.get("title"),
            "overview": item.get("contents"),
            "release_date": item.get("datetime"),
            "poster_url": item.get("thumbnail")
        })

    return normalized



# --- 봤어요 --- 엔드 포인트

@app.patch("/movies/{movie_id}/status")
def update_movie_status(movie_id: int, status: str, db: Session = Depends(get_db)):
    movie = db.query(Movie).filter(Movie.id == movie_id).first()
    if not movie:
        raise HTTPException(status_code=404, detail="Movie not found")

    movie.status = status
    db.commit()
    db.refresh(movie)
    return {"message": "Status updated"}

