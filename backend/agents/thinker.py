"""
Агент "Мислитель" - генерує думки та питання
"""
from typing import List, Dict
from backend.agents.base_agent import BaseAgent
from backend.config import PROMPTS_DIR, PROMPT_MODE


class ThinkerAgent(BaseAgent):
    """Мислитель - генерує ланцюжок думок для розв'язання задач"""
    
    def __init__(self, prompt_mode: str = None):
        # Вибір режиму промту
        mode = prompt_mode or PROMPT_MODE
        
        # Завантажуємо system prompt з файлу
        if mode == "compact":
            prompt_path = PROMPTS_DIR / "thinker_system_compact.txt"
        else:
            prompt_path = PROMPTS_DIR / "thinker_system_en.txt"
        
        with open(prompt_path, "r", encoding="utf-8") as f:
            system_prompt = f.read()
        
        super().__init__(system_prompt, "Мислитель")
        self.thought_counter = 0
    
    async def process_input(self, context_data: str) -> str:
        """
        Обробити дані від Контекст-менеджера і згенерувати ДУМКУ + ПИТАННЯ
        
        Args:
            context_data: Дані у форматі [ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]...[/ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]
        
        Returns:
            Відповідь у форматі:
            [ДУМКА_N] ... [/ДУМКА]
            [ПИТАННЯ] ... [/ПИТАННЯ]
        """
        self.thought_counter += 1
        
        # Підготовка повідомлень для API
        messages = self.get_messages_for_api(context_data)
        
        # Виклик DeepSeek API
        response = await self.call_deepseek_api(messages)
        
        # Зберігаємо в історію
        self.add_to_history("user", context_data)
        self.add_to_history("assistant", response)
        
        return response
    
    def reset(self):
        """Скинути лічильник думок та історію"""
        self.thought_counter = 0
        self.clear_history()
