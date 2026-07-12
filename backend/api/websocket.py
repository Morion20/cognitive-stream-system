"""
WebSocket handler для real-time комунікації з фронтендом
"""
from fastapi import WebSocket, WebSocketDisconnect
from typing import List, Dict
import json
import asyncio


class ConnectionManager:
    """Керує WebSocket з'єднаннями"""
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    
    async def connect(self, websocket: WebSocket):
        """Прийняти нове з'єднання"""
        await websocket.accept()
        self.active_connections.append(websocket)
    
    def disconnect(self, websocket: WebSocket):
        """Від'єднати клієнта"""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
    
    async def send_message(self, message: Dict, websocket: WebSocket):
        """Відправити повідомлення конкретному клієнту"""
        try:
            await websocket.send_json(message)
        except Exception as e:
            print(f"Error sending message: {e}")
            self.disconnect(websocket)
    
    async def broadcast(self, message: Dict):
        """Відправити повідомлення всім підключеним клієнтам"""
        # Send to all clients without blocking the caller; spawn per-connection tasks.
        for connection in list(self.active_connections):
            asyncio.create_task(self._safe_send(connection, message))

    async def _safe_send(self, connection: WebSocket, message: Dict):
        try:
            await connection.send_json(message)
        except Exception as e:
            # On error, disconnect the problematic connection to avoid backpressure
            print(f"WebSocket send error: {e}")
            self.disconnect(connection)


# Глобальний менеджер з'єднань
manager = ConnectionManager()


async def handle_websocket_iteration(iteration_num: int, agent_name: str, output: str, parsed_data: Dict):
    """
    Callback для orchestrator - відправляє оновлення через WebSocket
    """
    message = {
        "type": "iteration",
        "iteration": iteration_num,
        "agent": agent_name,
        "output": output,
        "parsed": parsed_data
    }
    # Fire-and-forget broadcast to avoid blocking orchestrator loop
    asyncio.create_task(manager.broadcast(message))


async def handle_websocket_complete(result: Dict):
    """
    Callback коли цикл завершено
    """
    message = {
        "type": "complete",
        "result": result
    }
    asyncio.create_task(manager.broadcast(message))
