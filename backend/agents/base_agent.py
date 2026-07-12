"""
Базовий клас для агентів
"""
from abc import ABC, abstractmethod
from typing import List, Dict, Optional
import json
import httpx
from backend.config import (
    DEEPSEEK_API_KEY, DEEPSEEK_API_URL, DEEPSEEK_MODEL,
    TEMPERATURE, MAX_TOKENS, CONTEXT_WINDOW_SIZE,
    LLM_PROVIDER, OPENAI_API_KEY, OPENAI_API_URL, OPENAI_MODEL
)


class BaseAgent(ABC):
    """Базовий клас для агентів (Мислитель, Контекст-менеджер)"""
    
    def __init__(self, system_prompt: str, name: str):
        self.system_prompt = system_prompt
        self.name = name
        self.conversation_history: List[Dict[str, str]] = []
    
    @abstractmethod
    def process_input(self, user_input: str) -> str:
        """Обробити вхідне повідомлення та повернути відповідь"""
        pass
    
    async def call_deepseek_api(
        self, 
        messages: List[Dict[str, str]], 
        use_json: bool = False,
        tools: Optional[List[Dict]] = None,
        max_tokens: Optional[int] = None
    ) -> str:
        """
        Виклик DeepSeek API з підтримкою розширених функцій
        
        Args:
            messages: Список повідомлень
            use_json: Використовувати JSON mode
            tools: Список інструментів для function calling
            max_tokens: Максимальна кількість токенів (default з config)
        """
        if LLM_PROVIDER == "openai":
            # Capability-ceiling experiment (11.07): gpt-5.6 rejects the
            # legacy max_tokens param (verified live — real 400 asking for
            # max_completion_tokens) and was only tested with default
            # temperature, so temperature is deliberately omitted here rather
            # than guessed at.
            api_url = OPENAI_API_URL
            request_data = {
                "model": OPENAI_MODEL,
                "messages": messages,
                "max_completion_tokens": max_tokens or MAX_TOKENS,
            }
            auth_key = OPENAI_API_KEY
        else:
            # Вибір URL залежно від features
            api_url = DEEPSEEK_API_URL
            if max_tokens and max_tokens > 4000:
                from backend.config import DEEPSEEK_API_URL_BETA
                api_url = DEEPSEEK_API_URL_BETA.replace("/beta", "") + "/v1/chat/completions"

            request_data = {
                "model": DEEPSEEK_MODEL,
                "messages": messages,
                "temperature": TEMPERATURE,
                "max_tokens": max_tokens or MAX_TOKENS
            }
            auth_key = DEEPSEEK_API_KEY

        # JSON mode
        if use_json:
            request_data["response_format"] = {"type": "json_object"}

        # Function calling
        if tools:
            request_data["tools"] = tools

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                api_url,
                headers={
                    "Authorization": f"Bearer {auth_key}",
                    "Content-Type": "application/json"
                },
                json=request_data
            )
            response.raise_for_status()
            data = response.json()
            
            # Повернути текст або tool_calls
            message = data["choices"][0]["message"]
            
            # Якщо є виклики функцій
            if "tool_calls" in message and message["tool_calls"]:
                return message  # Повертаємо весь message object
            
            return message["content"]
    
    def add_to_history(self, role: str, content: str):
        """Додати повідомлення до історії"""
        self.conversation_history.append({"role": role, "content": content})
    
    def clear_history(self):
        """Очистити історію"""
        self.conversation_history.clear()
    
    def apply_context_window(self, messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """
        🎯 Сliding window - тримати тільки останні N повідомлень
        Економія: ~70-80% токенів після 10+ ітерацій
        """
        if len(messages) <= CONTEXT_WINDOW_SIZE + 1:  # +1 для system prompt
            return messages
        
        # System prompt + останні N повідомлень
        return [messages[0]] + messages[-(CONTEXT_WINDOW_SIZE):]
    
    def get_messages_for_api(self, user_input: str) -> List[Dict[str, str]]:
        """Підготувати повідомлення для API з оптимізацією"""
        messages = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self.conversation_history)
        messages.append({"role": "user", "content": user_input})
        
        # Застосовуємо sliding window
        return self.apply_context_window(messages)

    def create_send_telegram_action(self, text: str, chat_id: Optional[int] = None) -> str:
        """Helper to create a structured ACTION block instructing the orchestrator
        to send a Telegram message. Returns a text block suitable to append to
        agent output so the parser will detect and route the action.

        Example output:
        [ACTION]
        action: ACT
        target: send_telegram_message
        command: {"text":"hello","chat_id":123}
        [/ACTION]
        """
        payload = {"text": text}
        if chat_id is not None:
            payload["chat_id"] = chat_id
        # embed JSON in command field
        cmd = json.dumps(payload, ensure_ascii=False)
        return (
            "[ACTION]\n"
            "action: ACT\n"
            "target: send_telegram_message\n"
            f"command: {cmd}\n"
            "reason: Agent requested outbound Telegram message.\n"
            "[/ACTION]"
        )
