"""
Базовий інтерфейс для інструментів (tools/plugins)
"""
from abc import ABC, abstractmethod
from typing import Any, Dict


class BaseTool(ABC):
    """
    Базовий клас для інструментів, які можуть використовувати агенти
    """
    
    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description
    
    @abstractmethod
    async def execute(self, **kwargs) -> Dict[str, Any]:
        """
        Виконати інструмент
        
        Returns:
            Dict з результатами виконання
        """
        pass
    
    def get_schema(self) -> Dict:
        """
        Отримати схему параметрів інструменту (для AI)
        """
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {}
        }
