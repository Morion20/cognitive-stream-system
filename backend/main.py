"""
FastAPI Backend для Cognitive Stream системи
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from backend.api import router
from backend.config import BASE_DIR


# Створення FastAPI app
app = FastAPI(
    title="Cognitive Stream System",
    description="Система безперервного когнітивного циклу з фазами сну та телеметрією",
    version="0.1.0"
)

# CORS для фронтенда
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # В продакшені вказати конкретні домени
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Підключення роутів
app.include_router(router)

@app.get("/health")
async def health_check():
    """Перевірка здоров'я сервера"""
    return {
        "status": "healthy",
        "service": "Cognitive Stream System",
        "version": "0.1.0"
    }


# Статичні файли (frontend) монтуємо після службових роутів,
# щоб не перекривати /health та API endpoints.
frontend_dir = BASE_DIR.parent / "frontend"
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        log_level="info"
    )
