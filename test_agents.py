"""
Простий тест для перевірки роботи Dual-Agent системи
"""
import asyncio
from backend.cycle import AgentOrchestrator


async def test_simple_task():
    """Тестова задача"""
    
    # Створити orchestrator з callback'ами для виводу
    async def on_iteration(iteration, agent, output, parsed):
        print(f"\n{'='*60}")
        print(f"Ітерація #{iteration} - {agent}")
        print(f"{'='*60}")
        print(output)
    
    async def on_complete(result):
        print(f"\n{'='*60}")
        print(f"ЗАВЕРШЕНО")
        print(f"{'='*60}")
        print(f"Успіх: {result['success']}")
        print(f"Ітерацій: {result['iterations']}")
    
    orchestrator = AgentOrchestrator(
        on_iteration_callback=on_iteration,
        on_complete_callback=on_complete
    )
    
    # Тестова задача
    task = """
    Розроби алгоритм для вибору найкращого маршруту доставки.
    Є 3 замовлення та 3 транспортних засоби.
    Потрібно оптимізувати час доставки.
    """
    
    print("🚀 Запуск тесту Dual-Agent системи...")
    print(f"📋 Задача: {task.strip()}")
    
    # Запустити (обмежити 5 ітераціями для тесту)
    result = await orchestrator.start_cycle(task, max_iterations=5)
    
    print("\n✅ Тест завершено!")
    print(f"Історія: {len(result['history'])} записів")


if __name__ == "__main__":
    asyncio.run(test_simple_task())
