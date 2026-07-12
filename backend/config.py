"""
Конфігурація для Cognitive Stream System
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Шляхи
BASE_DIR = Path(__file__).parent
PROMPTS_DIR = BASE_DIR / "prompts"
SESSION_STATE_FILE = BASE_DIR / "session_state.json"
# MemPalace memory paths
MEMPALACE_PATH = BASE_DIR.parent / "mempalace_palace"
MEMPALACE_RECALL_TOP_K = 15  # was 5 — too few for session context
# Legacy Aura path (kept for reference)
AURA_MEMORY_DIR = BASE_DIR / "aura_brain"

# DeepSeek API (ключ тільки з .env — без хардкод-фолбеку)
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_API_URL_BETA = "https://api.deepseek.com/beta"  # Для FIM, 8K tokens, Chat Prefix
DEEPSEEK_MODEL = "deepseek-chat"

# LLM provider switch — "deepseek" (default) or "openai". Capability-ceiling
# experiment (11.07): same judge stack, different underlying model, to test
# whether observed limits are model-dependent or structural. Default stays
# "deepseek" so nothing breaks unless explicitly switched.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "deepseek")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODEL = "gpt-5.6"  # verified live 11.07: real 200 response via this alias (routes to gpt-5.6-sol server-side)

# Налаштування агентів
MAX_ITERATIONS = 100000  # Soft ceiling for context_load calculation. The cycle runs indefinitely until stopped.
TEMPERATURE = 0.7
MAX_TOKENS = 4000  # Збільшено до 4K (8K доступно через beta URL)

# 🎯 ОПТИМІЗАЦІЯ ТОКЕНІВ
CONTEXT_WINDOW_SIZE = 40  # ~20 iterations of raw history. Model has 1M context — use it.
SUMMARIZE_OLD_CONTEXT = True  # Стискати старі повідомлення в короткий саммарі
COMPACT_PROMPTS = True  # Використовувати компактні системні промпти

# 🔄 РЕЖИМ ПРОМТІВ: "normal" (звичайний) або "compact" (економний)
PROMPT_MODE = "normal"  # Можна змінювати в runtime

# Metacognition (L1 appraisal + L3 strategic review)
L1_APPRAISAL_ENABLED = True
L1_APPRAISAL_TIMEOUT_SEC = 25      # reflex must be fast; on timeout the tick just continues
L3_REVIEW_INTERVAL = 40            # strategic review every N ticks
L3_REVIEW_MIN_GAP = 15             # min ticks between reviews (guards the critical-trigger path)
L3_REVIEW_TIMEOUT_SEC = 60

# Procedural memory (core/skills.py — перший модуль чистого ядра)
SKILLS_FILE = BASE_DIR / "skills.json"
SKILLS_RECALL_TOP_K = 3

# Associative memory graph (core/memory_graph.py — гіпокамп)
MEMORY_GRAPH_FILE = BASE_DIR / "memory_graph.json"
GRAPH_RECALL_TOP_K = 5

# Phase-completion judge (backend/cycle/phases.py) — is the plan converging
PHASE_LEDGER_FILE = BASE_DIR / "phase_ledger.json"
# How many recent L1-grounded ticks stay eligible as evidence for a later
# phase_complete: claim. Real verification and the claim that cites it are
# usually written on DIFFERENT ticks (run the audit, then write it up) — this
# window lets the claim reach back to the tick that actually produced the
# fact instead of requiring both in one breath. Small and short-lived on
# purpose: still a real, code-checked fact, just not an infinitely old one.
PHASE_EVIDENCE_CACHE_SIZE = 12

# Loop resilience
TICK_TIMEOUT_SEC = 60              # was hardcoded 30 — log showed frequent timeouts
SLEEP_REFLECTION_TIMEOUT_SEC = 90  # sleep API call must never hang or kill the loop
PERSIST_HISTORY_LIMIT = 300        # entries of history written to session_state.json
IN_MEMORY_HISTORY_LIMIT = 1000     # entries of history kept in RAM

# Cognitive cycle tuning
SLEEP_TRIGGER_THRESHOLD = 0.50  # was 0.78 — natural sleep after ~25-30 ticks
CRITICAL_SLEEP_PRESSURE = 0.85
FORCED_SLEEP_CONTEXT_RATIO = 0.60  # was 0.80 — force sleep earlier
MIN_AWAKE_TICKS_BETWEEN_SLEEP = 10
SURVIVABILITY_STALL_LIMIT = 8
SURVIVABILITY_CRITICAL_LIMIT = 15
NEED_RECOVERY_TARGET = 0.08
MAX_ACTIVE_NODES = 6
MAX_UNRESOLVED_ITEMS = 6
LONG_TERM_MEMORY_LIMIT = 24
AURA_RECALL_TOP_K = 5
ACTION_ENVIRONMENT_MODE = "act"
WSL_DEFAULT_DISTRO = "Ubuntu"
WSL_DEFAULT_USER = "morion"
WSL_DEFAULT_TIMEOUT = int(os.getenv("WSL_DEFAULT_TIMEOUT", "60"))
WSL_MAX_TIMEOUT = int(os.getenv("WSL_MAX_TIMEOUT", "300"))  # cap for agent-requested TIMEOUT
WSL_MAX_RETRIES = int(os.getenv("WSL_MAX_RETRIES", "2"))
WSL_BACKOFF = [1, 2]

# DeepSeek Features
USE_JSON_OUTPUT = False  # JSON mode для структурованих відповідей
USE_FUNCTION_CALLING = True  # Викликати функції/інструменти
USE_8K_TOKENS = False  # Використовувати 8K замість 4K (beta feature)

# WebSocket
WS_HEARTBEAT_INTERVAL = 30  # секунд
