# 🧠 Cognitive Stream System

> **Developed on DeepSeek V4 Flash** — the entire architecture (cognitive cycle, L1/L3 metacognition, PhaseLedger, memory systems, sleep consolidation) was designed, iterated, and tested using DeepSeek V4 Flash as the underlying model. The agent's reasoning patterns, appraisal reflexes, and strategic review behavior are shaped by this model's specific capabilities.

An autonomous AI agent with a continuous cognitive cycle, metacognition, and phase verification.

The system implements a **single-agent cognitive architecture**: one agent generates a stream of thoughts (ticks) that pass through a multi-layered validation system — from instant L1 appraisal to strategic L3 review. The core idea: the agent doesn't just "talk" — it **proves** phase completion through evidence-based verification, not model declarations.

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────┐
│                  Orchestrator                     │
│             (continuous tick cycle)               │
└──────────────────────┬───────────────────────────┘
                       │
     ┌─────────────────┼─────────────────┐
     ▼                 ▼                  ▼
┌─────────┐    ┌──────────────┐    ┌──────────────┐
│Cognitive│    │ Metacognition │    │   Sleep /    │
│ Agent   │    │  L1 + L3      │    │ Consolidation│
│ (tick)  │    │  Appraisal +  │    │  Reflector   │
└────┬────┘    │  Strategy     │    └──────────────┘
     │         └──────────────┘
     ▼
┌──────────────────────────────────────────────────┐
│                 Memory Systems                    │
│  ┌──────────┐ ┌──────────┐ ┌──────────────────┐  │
│  │ MemPalace│ │ Memory   │ │ Scratch + Skills │  │
│  │ (ChromaDB)│ │ Graph    │ │ (working memory) │  │
│  └──────────┘ └──────────┘ └──────────────────┘  │
└──────────────────────────────────────────────────┘
                       │
                       ▼
┌──────────────────────────────────────────────────┐
│              Environment World                    │
│         (WSL sandbox / file bridge)               │
│         Action execution + verification           │
└──────────────────────────────────────────────────┘
```

### Key Components

| Component | Role |
|---|---|
| **CognitiveAgent** | Generates one cognitive tick: thought → intention → action |
| **AppraisalAgent (L1)** | Per-tick reflex: verifies executed action against current commitment |
| **StrategicReviewer (L3)** | Periodic window review: continue / adjust / pivot |
| **SleepReflector** | Memory consolidation during sleep phases |
| **PhaseLedger** | Evidence-based verification of mission phase completion |
| **MemPalace** | Vector-based long-term memory (ChromaDB) |
| **MemoryGraph** | Associative memory graph ("hippocampus") |
| **ScratchMemory** | Working / short-term memory |
| **SkillLibrary** | Procedural memory (skills) |
| **EnvironmentWorld** | WSL sandbox for action execution |

### Work Cycle

1. **Tick** — CognitiveAgent generates thought, intention, action
2. **Action** — action executed in EnvironmentWorld (WSL)
3. **Appraisal (L1)** — result verified: verdict + evidence + directive
4. **Sleep check** — if sleep_pressure > threshold → sleep phase with consolidation
5. **L3 Review** — every N ticks: strategic analysis + directive
6. **Phase completion** — PhaseLedger checks if mission phase is actually complete

### Metacognition

**L1 Appraisal** — instant, stateless, single-shot. Checks whether the executed action:
- Matches the agent's commitment
- Has real execution evidence (not just "the model said so")
- Moves the mission forward (verdict: advanced / neutral / failed)

**L3 Strategic Review** — periodic, sees the aggregate picture:
- Whether the system is progressing, stagnating, or degrading
- Whether to pivot, adjust, or continue
- Issues a binding directive for subsequent ticks

**PhaseLedger** — answers the question neither L1 nor L3 ask: "is the plan converging — has any named body of work actually, provably, finished?"

## 📁 Project Structure

```
Project 1.7/
├── backend/                    # FastAPI backend
│   ├── main.py                 # Entry point: "Cognitive Stream System"
│   ├── config.py               # All configuration (cycle, memory, WSL)
│   ├── agents/                 # Agents
│   │   ├── cognitive_agent.py  # Main cognitive agent
│   │   ├── metacognition.py    # L1 Appraisal + L3 Strategic Reviewer
│   │   ├── sleep_reflector.py  # Sleep phase agent
│   │   ├── higher_reference.py # Higher-order reference service
│   │   ├── thinker.py          # [legacy] ThinkerAgent
│   │   └── context_manager.py  # [legacy] ContextManagerAgent
│   ├── cycle/                  # Cycle orchestration
│   │   ├── orchestrator.py     # Main loop (2359 lines)
│   │   ├── metacognition.py    # AppraisalLedger + grounding functions
│   │   ├── phases.py           # PhaseLedger
│   │   └── parser.py           # Structured output parser
│   ├── memory/                 # Memory systems
│   │   ├── mempalace_memory.py # ChromaDB vector memory
│   │   ├── scratch_memory.py   # Working memory
│   │   └── aura_memory.py      # [legacy] Aura memory
│   ├── environment_world.py    # WSL + file bridge environment
│   └── prompts/                # System prompts (easy to edit)
├── core/                       # Clean core (no backend dependencies)
│   ├── contracts.py            # Interfaces/contracts
│   ├── memory_graph.py         # Associative memory graph
│   ├── skills.py               # Procedural memory
│   └── README.md
├── v2/                         # Version 2 (simplified)
│   ├── agent/                  # Simplified agent
│   ├── env/                    # Tools (bash, opencode)
│   ├── memory/                 # Memory (palace, scratch, db)
│   └── server/                 # FastAPI + WebSocket
├── frontend/                   # SPA interface
├── tests/                      # WSL interaction tests
├── bridge_worker.py            # OpenCode/OpenClaw delegation
├── run.py                      # System launcher
└── requirements.txt
```

## 🚀 Quick Start

```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure .env
cp .env.example .env
# Edit: DEEPSEEK_API_KEY=your-key

# 3. Run
python run.py

# 4. Open http://127.0.0.1:8000
```

## Docker

```bash
docker compose up --build
```

## ⚙️ Key Configuration Parameters

| Parameter | Value | Description |
|---|---|---|
| `MAX_ITERATIONS` | 100,000 | Soft ceiling for context_load |
| `SLEEP_TRIGGER_THRESHOLD` | 0.50 | Sleep pressure threshold for sleep phase |
| `L1_APPRAISAL_ENABLED` | True | Per-tick verification |
| `L3_REVIEW_INTERVAL` | 40 | Strategic review every N ticks |
| `CONTEXT_WINDOW_SIZE` | 40 | History window for context |
| `WSL_DEFAULT_USER` | morion | WSL user for action execution |

## 📄 License

MIT
