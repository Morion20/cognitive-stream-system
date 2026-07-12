# Cognitive Stream System Architecture

> **Evolution:** The system started as Dual-Agent (Thinker + Context Manager) but evolved into a single-agent cognitive architecture with multi-layered metacognition. Legacy agents (`thinker.py`, `context_manager.py`) are preserved for compatibility, but the active cycle uses `CognitiveAgent` + `AppraisalAgent` + `SleepReflector` + `StrategicReviewer`.

## 🎯 Core Concept

**One agent, continuous stream of consciousness** — the system generates cognitive "ticks" (thought → intention → action → verification) in an endless cycle with periodic sleep phases for memory consolidation.

For each tick:
1. **CognitiveAgent** generates thought + intention + action
2. Action executes in **EnvironmentWorld** (WSL sandbox)
3. **AppraisalAgent (L1)** instantly verifies: verdict (advanced/neutral/failed) + evidence + directive
4. **PhaseLedger** checks evidence-based completion of mission phases
5. Periodically — **StrategicReviewer (L3)** analyzes aggregate progress

## 🧠 Key Agents

### CognitiveAgent (primary)
- **Role:** Generates the next cognitive tick
- **Input:** Full context (task, history, active nodes, unresolved items, self_state, L3 directive, recent appraisals, PhaseLedger)
- **Output:** Structured tick — [STATE], [THOUGHT], [SELF_STATE], [NEEDS], [ACTIVE_NODES], [UNRESOLVED], [MEMORY_CANDIDATES], [ACTION], [OUTWARD]
- **Prompt:** `cognitive_system_en.txt` (or `_compact.txt` for token savings)

### AppraisalAgent (L1 metacognition)
- **Role:** Per-tick reflex — verifies one executed action
- **Stateless:** Each call is fresh, no history
- **Budget:** 500 tokens (reflex must be fast)
- **Output:** [APPRAISAL] with VERDICT, DIRECTION, EVIDENCE, NOTE, DIRECTIVE

### StrategicReviewer (L3 metacognition)
- **Role:** Periodic strategic review
- **Frequency:** Every ~40 ticks (L3_REVIEW_INTERVAL)
- **Sees:** Aggregate statistics, trends, AppraisalLedger
- **Output:** [STRATEGIC_REVIEW] with ASSESSMENT, DIRECTIONS, DIRECTIVE

### SleepReflector
- **Role:** Memory consolidation during sleep phases
- **Trigger:** sleep_pressure > SLEEP_TRIGGER_THRESHOLD (0.50)
- **Process:** Review recent events → consolidate into MemPalace → clear scratch

## 🔄 Cycle (Orchestrator)

```
┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐
│  THOUGHT │───▶│  ACTION  │───▶│ APPRAISAL│───▶│  SLEEP?  │
│ (cognitive│    │ (env     │    │   (L1)   │    │  check   │
│   tick)   │    │  world)  │    │          │    │          │
└──────────┘    └──────────┘    └──────────┘    └────┬─────┘
     ▲                                              │
     │              ┌──────────┐                     ▼
     │              │   L3     │              ┌─────────────┐
     └──────────────│ STRATEGY │◀─────────────│   SLEEP +   │
                    │ (every N)│              │ CONSOLIDATE │
                    └──────────┘              └─────────────┘
```

## 📊 Memory Systems

| System | Type | Implementation |
|---|---|---|
| **MemPalace** | Long-term (vector) | ChromaDB, embedding via DeepSeek |
| **MemoryGraph** | Associative ("hippocampus") | JSON graph: nodes + weighted edges |
| **ScratchMemory** | Working / short-term | In-memory dict, cleared after sleep |
| **SkillLibrary** | Procedural | JSON: skills with triggers + steps |
| **HigherReference** | Higher-order reference | Semantic search via MemPalace |
| **AppraisalLedger** | L1 history | In-memory: recent verdicts + directions |
| **PhaseLedger** | Completed phases | JSON: evidence-verified phases |

## 🔌 Environment (EnvironmentWorld)

- **WSL sandbox** — bash command execution in WSL2 (Ubuntu, user `morion`)
- **File bridge** — command/response exchange via filesystem
- **External contact detection** — verifies whether curl/web requests actually reached an external host

## 🛡️ Verification (not declaration)

Central architectural idea: **the agent does not trust its own word.**

- **L1 Appraisal** requires EVIDENCE from real command output
- **PhaseLedger** requires minimum 3 advanced directions to verify a phase
- **External contact detection** distinguishes real HTTP requests from localhost simulation
- **Phase evidence cache** allows a claim to reference verification from a previous tick

## 📁 Legacy Components

| File | Status |
|---|---|
| `backend/agents/thinker.py` | Legacy. Preserved for compatibility |
| `backend/agents/context_manager.py` | Legacy. Preserved for compatibility |
| `backend/memory/aura_memory.py` | Legacy. Replaced by MemPalace |
| `backend/environment_world_legacy.py` | Legacy. Replaced by environment_world.py |

## 🚀 Production Readiness

- [x] WSL sandbox for safe execution
- [x] Multi-layered verification (L1 + L3 + PhaseLedger)
- [x] State persistence (pause/resume)
- [ ] Authentication (JWT)
- [ ] Session database
- [ ] Monitoring (Prometheus)
- [ ] Horizontal scaling
