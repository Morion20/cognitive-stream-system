"""
API routes для FastAPI
"""
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from typing import Optional
from backend.cycle import AgentOrchestrator
from backend.api.websocket import manager, handle_websocket_iteration, handle_websocket_complete
from backend.config import SESSION_STATE_FILE


router = APIRouter()

# Глобальний orchestrator (для production краще використовувати session management)
current_orchestrator: Optional[AgentOrchestrator] = None


def load_persisted_session() -> dict:
    if not SESSION_STATE_FILE.exists():
        return {}

    try:
        return json.loads(SESSION_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


class TaskRequest(BaseModel):
    """Модель для запиту нової задачі"""
    task: str
    max_iterations: Optional[int] = 50
    use_json_mode: Optional[bool] = False
    use_8k_tokens: Optional[bool] = False
    temperature: Optional[float] = 0.7
    prompt_mode: Optional[str] = "normal"  # "normal" або "compact"
    environment_mode: Optional[str] = "act"


class TaskResponse(BaseModel):
    """Відповідь після запуску задачі"""
    success: bool
    message: str
    session_id: Optional[str] = None


class ContextInput(BaseModel):
    """Модель для введення додаткової інформації в цикл"""
    information: str


@router.post("/api/task/start", response_model=TaskResponse)
async def start_task(request: TaskRequest):
    """
    Запустити нову задачу для когнітивного циклу
    """
    global current_orchestrator
    
    # Перевірка чи вже запущено
    if current_orchestrator and current_orchestrator.is_running:
        raise HTTPException(status_code=400, detail="Task already running")
    
    # Перевірка режиму промту
    prompt_mode = request.prompt_mode or "normal"
    if prompt_mode not in ["normal", "compact"]:
        raise HTTPException(status_code=400, detail="Invalid prompt_mode. Use 'normal' or 'compact'")
    environment_mode = (request.environment_mode or "propose").lower()
    if environment_mode not in ["observe", "propose", "act"]:
        raise HTTPException(status_code=400, detail="Invalid environment_mode. Use 'observe', 'propose', or 'act'")
    
    # Створити новий orchestrator з callback'ами
    current_orchestrator = AgentOrchestrator(
        on_iteration_callback=handle_websocket_iteration,
        on_complete_callback=handle_websocket_complete,
        prompt_mode=prompt_mode,
        environment_mode=environment_mode,
    )
    
    # Запустити в фоновому режимі
    import asyncio
    asyncio.create_task(
        current_orchestrator.start_cycle(
            request.task, 
            request.max_iterations
        )
    )
    
    return TaskResponse(
        success=True,
        message=f"Task started successfully (prompt_mode: {prompt_mode}, environment_mode: {environment_mode})"
    )


@router.post("/api/task/stop")
async def stop_task():
    """
    Зупинити поточну задачу
    """
    global current_orchestrator
    
    # If an in-memory orchestrator exists, stop it.
    if current_orchestrator and current_orchestrator.is_running:
        current_orchestrator.stop_cycle()
        return {"success": True, "message": "Task stopped"}

    # If no in-memory orchestrator, update persisted session to stopped (idempotent)
    persisted = load_persisted_session()
    try:
        persisted_updated = bool(persisted)
        persisted["running"] = False
        persisted["paused"] = False
        persisted["last_stop_reason"] = "Stopped via API (no in-memory orchestrator)"
        SESSION_STATE_FILE.write_text(json.dumps(persisted, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"success": True, "message": "Task stopped (persisted state updated)", "was_persisted": persisted_updated}
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to update persisted session state")


@router.post("/api/task/pause")
async def pause_task():
    """
    Призупинити поточну задачу
    """
    global current_orchestrator
    
    # If an in-memory orchestrator exists, pause it.
    if current_orchestrator and current_orchestrator.is_running:
        current_orchestrator.is_paused = True
        return {"success": True, "message": "Task paused", "is_paused": True}

    # Otherwise update persisted session (idempotent)
    persisted = load_persisted_session()
    try:
        persisted_updated = bool(persisted)
        persisted["paused"] = True
        # Keep running flag as-is (default False)
        SESSION_STATE_FILE.write_text(json.dumps(persisted, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"success": True, "message": "Task paused (persisted state updated)", "is_paused": True, "was_persisted": persisted_updated}
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to update persisted session state")


@router.post("/api/task/resume", response_model=TaskResponse)
async def resume_task_cycle():
    """
    Resume the agent from its last persisted state.
    Loads the saved task and continues the cognitive cycle.
    """
    global current_orchestrator
    
    if current_orchestrator and current_orchestrator.is_running:
        raise HTTPException(status_code=400, detail="Task already running")
    
    persisted = load_persisted_session()
    task = persisted.get("task", "").strip()
    if not task:
        raise HTTPException(status_code=400, detail="No persisted task to resume. Start a new task first.")
    
    prompt_mode = persisted.get("prompt_mode", "normal")
    
    current_orchestrator = AgentOrchestrator(
        on_iteration_callback=handle_websocket_iteration,
        on_complete_callback=handle_websocket_complete,
        prompt_mode=prompt_mode,
    )
    
    import asyncio
    asyncio.create_task(current_orchestrator.start_cycle(task))
    
    return TaskResponse(
        success=True,
        message=f"Resumed task: {task[:80]}..."
    )


@router.get("/api/task/status")
async def get_status():
    """
    Отримати статус поточної задачі
    """
    global current_orchestrator
    
    if not current_orchestrator:
        persisted = load_persisted_session()
        return {
            "running": bool(persisted.get("running", False)),
            "is_paused": bool(persisted.get("paused", False)),
            "paused": bool(persisted.get("paused", False)),
            "iteration": persisted.get("iteration", 0),
            "total_iterations": len(persisted.get("history", [])),
            "stats": persisted.get("stats", {}),
            "phase": persisted.get("stats", {}).get("current_phase", "idle"),
            "stop_reason": persisted.get("last_stop_reason", persisted.get("stats", {}).get("stop_reason", "")),
            "last_completion_signal": persisted.get("last_completion_signal", persisted.get("stats", {}).get("last_completion_signal", ""))
        }

    stats = current_orchestrator.get_dashboard_stats()
    
    return {
        "running": current_orchestrator.is_running,
        "is_paused": bool(current_orchestrator.is_paused),
        "iteration": current_orchestrator.current_iteration,
        "total_iterations": len(current_orchestrator.iteration_history),
        "stats": stats,
        "phase": stats.get("current_phase", "awake"),
        "stop_reason": stats.get("stop_reason", ""),
        "last_completion_signal": stats.get("last_completion_signal", "")
    }


@router.get("/api/task/history")
async def get_history():
    """
    Отримати історію всіх ітерацій
    """
    global current_orchestrator
    
    if not current_orchestrator or not current_orchestrator.iteration_history:
        persisted = load_persisted_session()
        return {"history": persisted.get("history", [])}
    
    return {"history": current_orchestrator.iteration_history}


@router.get("/api/task/summary")
async def get_summary():
    """
    Отримати текстове резюме розмови
    """
    global current_orchestrator
    
    if not current_orchestrator:
        persisted = load_persisted_session()
        history = persisted.get("history", [])
        if not history:
            return {"summary": "No task running"}
        summary = []
        for entry in history:
            summary.append(f"\n{'=' * 60}")
            summary.append(f"Такт #{entry['iteration']} - {entry['agent']}")
            summary.append(f"{'=' * 60}")
            summary.append(entry["raw_output"])
        return {"summary": "\n".join(summary)}
    
    summary = current_orchestrator.get_conversation_summary()
    return {"summary": summary}


class ContextInput(BaseModel):
    """Модель для введення додаткової інформації в цикл"""
    information: str


@router.post("/api/task/inject-context")
async def inject_context(request: ContextInput):
    """
    Внести додаткову інформацію в контекст під час роботи
    Інформація буде передана Контекст-менеджеру на наступній ітерації
    """
    global current_orchestrator
    
    if not current_orchestrator or not current_orchestrator.is_running:
        raise HTTPException(status_code=400, detail="No task running")
    
    if not request.information.strip():
        raise HTTPException(status_code=400, detail="Information cannot be empty")
    
    current_orchestrator.inject_external_context(request.information)
    
    return {
        "success": True, 
        "message": "Information queued for next cognitive tick",
        "info_length": len(request.information)
    }


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint для real-time оновлень
    """
    await manager.connect(websocket)
    
    try:
        # Відправити привітальне повідомлення
        await manager.send_message({
            "type": "connected",
            "message": "Connected to Dual-Agent System"
        }, websocket)
        
        # Тримаємо з'єднання відкритим
        while True:
            # Чекаємо на повідомлення від клієнта
            data = await websocket.receive_text()
            
            # Можна обробити команди від клієнта тут
            # Наприклад: {"command": "ping"}
            
    except WebSocketDisconnect:
        manager.disconnect(websocket)



