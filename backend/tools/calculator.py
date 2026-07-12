"""
Приклад інструменту - калькулятор
"""
from backend.tools.base_tool import BaseTool
from typing import Any, Dict


class CalculatorTool(BaseTool):
    """Простий калькулятор для математичних операцій"""
    
    def __init__(self):
        super().__init__(
            name="calculator",
            description="Виконує математичні обчислення"
        )
    
    async def execute(self, expression: str) -> Dict[str, Any]:
        """
        Обчислити математичний вираз
        
        Args:
            expression: Математичний вираз (наприклад, "2 + 2 * 3")
        
        Returns:
            {"result": результат, "success": True/False}
        """
        try:
            # УВАГА: eval() небезпечний в продакшені!
            # Це лише приклад. Використовуйте безпечний парсер виразів
            result = eval(expression, {"__builtins__": {}}, {})
            
            return {
                "success": True,
                "result": result,
                "expression": expression
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "expression": expression
            }
    
    def get_schema(self) -> Dict:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "expression": {
                    "type": "string",
                    "description": "Математичний вираз для обчислення"
                }
            }
        }
