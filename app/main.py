"""FastAPI application entry point, router registration, and frontend serving."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - ensures all SQLAlchemy models are registered before create_all
from app.config import settings
from app.database import Base, engine, get_db
from app.routers import auth, chat, documents, payments

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create database tables automatically when the server starts."""
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Chat with your PDF documents using RAG and paid credits.",
    version="1.0.0",
    lifespan=lifespan,
)

# Allow frontend requests cleanly across local dev ports if needed
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/info")
def api_info():
    """JSON welcome endpoint for API health checks."""
    return {
        "app": settings.APP_NAME,
        "status": "running",
        "docs": "/docs",
    }


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    """Verify that the API and database connection are healthy."""
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "database": "connected",
    }


# Register API routers
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(payments.router)

# Mount the plain HTML/CSS/JS frontend at '/' after API routes
if FRONTEND_DIR.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=str(FRONTEND_DIR), html=True),
        name="frontend",
    )
