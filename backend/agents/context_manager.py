"""
Агент "Контекст-менеджер" - керує контекстом та даними для Мислителя
"""
from typing import List, Dict
from backend.agents.base_agent import BaseAgent
from backend.config import PROMPTS_DIR, PROMPT_MODE


class ContextManagerAgent(BaseAgent):
    """Контекст-менеджер - аналізує думки Мислителя та надає контекст"""
    
    def __init__(self, prompt_mode: str = None):
        # Вибір режиму промту
        mode = prompt_mode or PROMPT_MODE
        
        # Завантажуємо system prompt з файлу
        if mode == "compact":
            prompt_path = PROMPTS_DIR / "context_manager_system_compact.txt"
        else:
            prompt_path = PROMPTS_DIR / "context_manager_system_en.txt"
        
        with open(prompt_path, "r", encoding="utf-8") as f:
            system_prompt = f.read()
        
        super().__init__(system_prompt, "Контекст-менеджер")
        
        # Зберігання основних даних задачі
        self.task_data: Dict = {}
        self.accumulated_facts: List[str] = []
    
    async def process_input(self, thinker_output: str) -> str:
        """
        Обробити ДУМКУ та ПИТАННЯ від Мислителя
        
        Args:
            thinker_output: Відповідь Мислителя у форматі
                           [ДУМКА_N]...[/ДУМКА][ПИТАННЯ]...[/ПИТАННЯ]
        
        Returns:
            Відповідь у форматі:
            [ДАНІ_ДЛЯ_МИСЛИТЕЛЯ] ... [/ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]
            [КОМАНДА_ДЛЯ_СИСТЕМИ] ... [/КОМАНДА_ДЛЯ_СИСТЕМИ]
        """
        # Підготовка повідомлень для API
        messages = self.get_messages_for_api(thinker_output)
        
        # Виклик DeepSeek API
        response = await self.call_deepseek_api(messages)
        
        # Зберігаємо в історію
        self.add_to_history("user", thinker_output)
        self.add_to_history("assistant", response)
        
        return response
    
    def set_initial_task(self, task_description: str):
        """Встановити початкову задачу"""
        self.task_data = {"description": task_description}
    
    def add_fact(self, fact: str):
        """Додати факт до акумульованих"""
        self.accumulated_facts.append(fact)
    
    def reset(self):
        """Скинути контекст"""
        self.task_data.clear()
        self.accumulated_facts.clear()
        self.clear_history()
