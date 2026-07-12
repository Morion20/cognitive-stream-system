# 📝 Changelog

## Version 0.2.0 - Dashboard Edition (2026-01-27)

### 🎛️ Major Features

#### Command Center Dashboard
- **3-панельний інтерфейс** - Керування, Вивід, Статистика
- **Real-time моніторинг** - Кожна ітерація в живому режимі
- **Візуальна статистика** - Прогрес-бари, лічильники, графіки
- **Системний статус** - Моніторинг стану системи

#### Розширені можливості керування
- ✅ **Пауза/Відновлення** - Призупинка без втрати прогресу
- ✅ **Гнучкі параметри** - Температура, макс ітерації, режими
- ✅ **Очистка виводу** - Швидке скидання для нових задач

#### DeepSeek API Integration
- ✅ **JSON Output Mode** - Структуровані відповіді
- ✅ **Function Calling** - Підтримка інструментів
- ✅ **8K Tokens** - Збільшений ліміт (beta feature)
- ✅ **Розширений API** - Всі можливості DeepSeek

### 🔧 Backend Improvements

#### API Endpoints (NEW)
- `POST /api/task/pause` - Призупинити задачу
- `POST /api/task/resume` - Відновити задачу
- `GET /api/task/status` - Розширена статистика

#### Orchestrator Updates
- Підтримка паузи без втрати стану
- Покращена обробка циклів
- Оптимізація performance

#### Agent Enhancements
- Розширений `call_deepseek_api()` метод
- Підтримка JSON mode
- Підтримка function calling
- Гнучкі параметри токенів

### 🎨 Frontend Improvements

#### Dashboard (frontend/dashboard.html)
- Професійний 3-панельний дизайн
- Темна тема оптимізована для тривалої роботи
- Адаптивна верстка
- Smooth анімації та transitions

#### Statistics Panel
- Real-time лічильники
- Прогрес-бар з відсотками
- Системна інформація
- Автооновлення кожні 5 секунд

#### Output Panel
- Диференціація агентів кольором
- Автопрокрутка до нової ітерації
- Красиві карточки для кожної ітерації
- Фінальна карточка завершення

### 📚 Documentation

#### New Files
- `DASHBOARD_GUIDE.md` - Повний гайд по Dashboard
- `QUICKSTART.md` - Швидкий старт за 3 хвилини
- `ARCHITECTURE.md` - Детальна архітектура

#### Updated Files
- `README.md` - Оновлено з новими features
- `config.py` - Додано DeepSeek параметри

### 🐛 Bug Fixes
- Виправлено scope issues у WebSocket
- Покращена стабільність з'єднання
- Оптимізовано memory usage

---

## Version 0.1.0 - Initial Release (2026-01-27)

### ⭐ Core Features

#### Dual-Agent System
- **Мислитель** - Генерує думки та питання
- **Контекст-менеджер** - Надає контекст та дані
- **Orchestrator** - Керує циклом взаємодії

#### Backend (FastAPI)
- REST API endpoints
- WebSocket для real-time
- Модульна архітектура
- Плагінна система інструментів

#### Frontend
- Простий веб-інтерфейс
- Real-time оновлення
- Базовий контроль (start/stop)

#### System Prompts
- Окремі файли для кожного агента
- Легко редагувати без зміни коду
- Українська мова

### 📦 Structure
- `backend/` - Python FastAPI backend
- `frontend/` - HTML/CSS/JS frontend
- `backend/prompts/` - System prompts
- `backend/tools/` - Інструменти (базова структура)

### 🚀 Quick Start
- `setup.bat` - Автоматична установка
- `start.bat` - Швидкий запуск
- `run.py` - Python запуск
- `test_agents.py` - Консольний тест

---

## Roadmap

### Version 0.3.0 (Planned)
- [ ] Збереження сесій у database
- [ ] Історія всіх запусків
- [ ] Експорт результатів (JSON, MD, PDF)
- [ ] Порівняння різних запусків

### Version 0.4.0 (Planned)
- [ ] Система досвіду (memory/experience)
- [ ] Більше інструментів (web search, file ops)
- [ ] Візуалізація граф міркувань
- [ ] Multi-user підтримка

### Future Ideas
- [ ] Голосове управління
- [ ] Мобільна версія Dashboard
- [ ] Інтеграція з іншими LLM
- [ ] Темплейти для типових задач
- [ ] AI-генерація system prompts
