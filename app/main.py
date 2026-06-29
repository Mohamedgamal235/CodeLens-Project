from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.db.database import Base, engine
from app.models import chat as chat_model  # noqa: F401 - register SQLAlchemy table
from app.models import project as project_model  # noqa: F401 - register SQLAlchemy tables
from app.routers.analysis_router import router as analysis_router
from app.routers.chat_router import router as chat_router
from app.routers.project_router import router as project_router
from app.routers.slides_router import router as slides_router


Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(project_router)
app.include_router(analysis_router)
app.include_router(chat_router)
app.include_router(slides_router)


@app.get("/")
def root():
    return {
        "message": "CodeLens merged app is running",
        "docs": "/docs",
        "upload_zip_or_files": "POST /api/projects/upload",
        "import_github": "POST /api/projects/import-github",
        "build_rag_index": "POST /api/rag/{project_id}/index",
        "chat": "POST /api/chat/{project_id}",
        "generate_slides": "POST /api/slides/{project_id}/generate",
    }


@app.get("/health")
def health_check():
    return {"status": "ok"}
