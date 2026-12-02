from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import init_db
from app.routers import courses, documents, lessons, settings

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="DocuTutor",
    description="Ứng dụng web phân tích tài liệu và dạy học chính xác bám sát nguồn gốc",
    version="0.1.0",
    lifespan=lifespan,
)

api_router = APIRouter(prefix="/api/v1")


@api_router.get("/health")
def health_check():
    return {"status": "ok", "app": "DocuTutor"}


api_router.include_router(documents.router)
api_router.include_router(courses.router)
api_router.include_router(lessons.router)
api_router.include_router(settings.router)

app.include_router(api_router)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))
