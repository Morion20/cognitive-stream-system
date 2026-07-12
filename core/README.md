# core/ — чисте когнітивне ядро

П'ять контрактів ([contracts.py](contracts.py)) + перші чисті модулі.
Легасі `backend/` не переписується — він **задушується** (strangler):
модуль за модулем виноситься сюди, старий код вмирає природно.

## Карта міграції

| Контракт | Поточна реалізація (legacy) | Статус |
|---|---|---|
| Drives | `backend/cycle/orchestrator.py::_compute_needs_state` + survivability | 🔴 у legacy |
| Workspace | `backend/cycle/orchestrator.py::_build_tick_prompt` | 🔴 у legacy |
| MemoryLayer: scratch | `backend/memory/scratch_memory.py` | 🔴 у legacy |
| MemoryLayer: епізодична/семантична | `backend/memory/mempalace_memory.py` (MemPalace) + **`core/memory_graph.py`** (асоціативний граф, паралельно) | 🟡 граф у ядрі, MemPalace у legacy |
| **MemoryLayer: процедурна (навички)** | **`core/skills.py`** | 🟢 **чисте ядро** |
| **Реконсолідація переконань** | **`core/memory_graph.py::apply_belief_update`** ([BELIEF_UPDATES] зі сну) | 🟢 **чисте ядро** |
| Metacognition | `backend/cycle/metacognition.py` (ledger) + L1/L3 у orchestrator | 🟡 наполовину: ledger чистий, розклад у legacy |
| World | `backend/environment_world.py` | 🔴 у legacy |

## Правила ядра

1. `core/` не імпортує з `backend/` — ніколи. Залежність тільки в один бік.
2. Кожен модуль ядра — без зовнішніх залежностей понад stdlib (поки можливо).
3. Кожна міграція супроводжується метриками до/після (`scripts/metacognition_metrics.py`).
4. Функції мозку переносяться, механізми — ні (сон не блокує, забування кероване).
