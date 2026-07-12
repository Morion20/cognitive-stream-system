"""
Configuration — loaded from .env, no hardcoded secrets.
"""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Paths
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "shared.db"
PROMPTS_DIR = BASE_DIR / "agent" / "prompts"
# Look for mission file: first in v2/, then in parent project folder
MISSION_FILE = (
    BASE_DIR / "GLOBAL_MISSION.txt"
    if (BASE_DIR / "GLOBAL_MISSION.txt").exists()
    else BASE_DIR.parent / "GLOBAL_MISSION.txt"
)

# DeepSeek API
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "4000"))

# WSL
WSL_DISTRO = os.getenv("WSL_DISTRO", "Ubuntu")
WSL_USER = os.getenv("WSL_USER", "morion")
WSL_TIMEOUT = int(os.getenv("WSL_TIMEOUT", "60"))
WSL_AGENT_BASE = f"/home/{os.getenv('WSL_USER', 'morion')}/agents"
# Shared workspace — persists across sessions, visible to all agents
WSL_SHARED_WORKSPACE = f"/home/{os.getenv('WSL_USER', 'morion')}/agents/shared"

# OpenCode CLI
OPENCODE_BIN = f"/home/{os.getenv('WSL_USER', 'morion')}/.local/node_modules/.bin/opencode"
OPENCODE_MODEL = os.getenv("OPENCODE_MODEL", "deepseek/deepseek-chat")
OPENCODE_TIMEOUT = int(os.getenv("OPENCODE_TIMEOUT", "900"))
OPENCODE_MAX_CONCURRENT = int(os.getenv("OPENCODE_MAX_CONCURRENT", "3"))

# Agent cycle
TICKS_BEFORE_SLEEP = int(os.getenv("TICKS_BEFORE_SLEEP", "30"))
MAX_SCRATCH_RECORDS = 200
PALACE_RECALL_TOP_K = 10

# Temperature divergence per agent (base + index * step)
TEMPERATURE_BASE = float(os.getenv("TEMPERATURE_BASE", "0.75"))
TEMPERATURE_STEP = float(os.getenv("TEMPERATURE_STEP", "0.03"))

# Server
SERVER_HOST = os.getenv("SERVER_HOST", "127.0.0.1")
SERVER_PORT = int(os.getenv("SERVER_PORT", "8000"))

# Platform detection
IS_WINDOWS = sys.platform == "win32"
IS_WSL = (
    Path("/proc/version").exists()
    and "microsoft" in Path("/proc/version").read_text().lower()
)
