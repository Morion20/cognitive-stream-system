"""
Orchestrator for the single-agent cognitive cycle with sleep and visualization data.
"""
import asyncio
import json
import re
import time
import logging
from datetime import datetime
from typing import Callable, Dict, List, Optional

from backend.agents import (
    AppraisalAgent,
    CognitiveAgent,
    SleepReflectorAgent,
    StrategicReviewerAgent,
)
from backend.config import (
    ACTION_ENVIRONMENT_MODE,
    BASE_DIR,
    CRITICAL_SLEEP_PRESSURE,
    MEMPALACE_RECALL_TOP_K,
    FORCED_SLEEP_CONTEXT_RATIO,
    IN_MEMORY_HISTORY_LIMIT,
    L1_APPRAISAL_ENABLED,
    L1_APPRAISAL_TIMEOUT_SEC,
    L3_REVIEW_INTERVAL,
    L3_REVIEW_MIN_GAP,
    L3_REVIEW_TIMEOUT_SEC,
    LONG_TERM_MEMORY_LIMIT,
    MAX_ACTIVE_NODES,
    MAX_ITERATIONS,
    MAX_UNRESOLVED_ITEMS,
    MEMORY_GRAPH_FILE,
    GRAPH_RECALL_TOP_K,
    MIN_AWAKE_TICKS_BETWEEN_SLEEP,
    NEED_RECOVERY_TARGET,
    PERSIST_HISTORY_LIMIT,
    PHASE_EVIDENCE_CACHE_SIZE,
    PHASE_LEDGER_FILE,
    SESSION_STATE_FILE,
    SKILLS_FILE,
    SKILLS_RECALL_TOP_K,
    SLEEP_REFLECTION_TIMEOUT_SEC,
    SLEEP_TRIGGER_THRESHOLD,
    SURVIVABILITY_CRITICAL_LIMIT,
    SURVIVABILITY_STALL_LIMIT,
    TICK_TIMEOUT_SEC,
)
from core.skills import SkillLibrary
from core.memory_graph import MemoryGraph
from backend.cycle.metacognition import (
    AppraisalLedger,
    ground_appraisal,
    ground_phase_completion,
    ground_strategic_review,
)
from backend.cycle.phases import PhaseLedger
from backend.cycle.parser import (
    parse_appraisal,
    parse_cognitive_output,
    parse_sleep_reflection,
    parse_strategic_review,
)
from backend.environment_world import EnvironmentWorld
from backend.memory import MemPalaceMemoryService
from backend.memory.scratch_memory import ScratchMemory
from backend.agents.higher_reference import HigherReferenceService


class AgentOrchestrator:
    """Runs the cognitive stream, sensory checks, and sleep consolidation."""

    def __init__(
        self,
        on_iteration_callback: Optional[Callable] = None,
        on_complete_callback: Optional[Callable] = None,
        prompt_mode: str = "normal",
        environment_mode: str = ACTION_ENVIRONMENT_MODE,
    ):
        self.cognitive_agent = CognitiveAgent(prompt_mode=prompt_mode)
        self.sleep_reflector = SleepReflectorAgent(prompt_mode=prompt_mode)
        self.appraisal_agent = AppraisalAgent()
        self.strategic_reviewer = StrategicReviewerAgent()
        self.memory_service = MemPalaceMemoryService()
        self.scratch = ScratchMemory()
        self.higher_reference = HigherReferenceService(memory_service=self.memory_service)
        self.environment_world = EnvironmentWorld(mode=environment_mode)
        # Start environment if it exposes a start method (Telegram will)
        try:
            start_fn = getattr(self.environment_world, "start", None)
            if callable(start_fn):
                try:
                    start_fn()
                except Exception:
                    pass
        except Exception:
            pass

        # Keep backward-compatible callback setter if present
        try:
            set_cb = getattr(self.environment_world, "set_command_complete_callback", None)
            if callable(set_cb):
                set_cb(self._on_wsl_command_update)
        except Exception:
            pass
        self.prompt_mode = prompt_mode
        self.environment_mode = environment_mode

        self.on_iteration = on_iteration_callback
        self.on_complete = on_complete_callback

        self.iteration_history: List[Dict] = []
        self.current_iteration = 0
        self.max_iterations = MAX_ITERATIONS
        self.is_running = False
        self.is_paused = False

        self.task = ""
        self.pending_external_inputs: List[str] = []
        self.recent_thoughts: List[str] = []
        self.recent_thought_types: List[str] = []
        self.recent_token_sets: List[set] = []
        self.sensory_buffer: List[Dict[str, str]] = []
        self.sleep_memory_buffer: List[Dict[str, str]] = []
        self.sleep_archive: List[Dict[str, str]] = []
        self.active_nodes: List[str] = []
        self.unresolved_items: List[str] = []
        self.last_external_contact_iteration = 0
        self.last_sleep_summary = ""
        self.last_outward_message = ""
        self.last_stop_reason = ""
        self.last_completion_signal = ""
        self.completion_signals = 0
        self.last_sleep_iteration = -MIN_AWAKE_TICKS_BETWEEN_SLEEP
        self.consecutive_sleep_cycles = 0
        self.bridge_pending = False
        self.bridge_sent_tick = 0
        self.bridge_last_response = ""
        self.self_state = self._default_self_state()
        self.needs_state = self._default_needs_state()
        self.survivability_state = self._default_survivability_state()
        self.dominant_need_history: List[str] = []
        self.stalled_need_ticks = 0
        self.last_success_iteration = 0
        self.last_persistent_recall = "- no persistent recall"
        self.last_sleep_memory_summary = "Aura sleep consolidation has not run yet."
        self.last_world_result = "No action-world loop has run yet."
        self.action_events = 0
        # ── Procedural memory (skills) — clean-core module ──
        self.skills = SkillLibrary(SKILLS_FILE)
        # ── Associative memory graph (hippocampus) — clean-core module ──
        self.memory_graph = MemoryGraph(MEMORY_GRAPH_FILE)
        # ── Metacognition state (L1 + L3) ──
        self.appraisal_ledger = AppraisalLedger()
        self.last_appraisal = ""            # formatted verdict of the most recent appraisal
        self.strategic_directive = ""       # binding directive from the last L3 review
        self.last_l3_iteration = 0
        self.l3_review_count = 0
        # ── Phase-completion judge: is the PLAN converging, not just one tick ──
        self.phase_ledger = PhaseLedger(PHASE_LEDGER_FILE)
        # Rolling window of recently L1-grounded facts, eligible as evidence
        # for a LATER phase_complete: claim — verification and the claim that
        # cites it are usually different ticks. Not persisted: it's a short
        # working window, not a durable record (the PhaseLedger is that).
        self.recent_verified_facts: List[Dict[str, object]] = []
        self.last_metrics = {
            "novelty": 1.0,
            "repetition": 0.0,
            "uncertainty": 0.0,
            "context_load": 0.0,
            "sleep_pressure": 0.0,
        }
        self._last_persist_time = 0.0
        self._persist_debounce_sec = 2.0
        self._history_log = SESSION_STATE_FILE.with_name("session_history.log")
        self.logger = logging.getLogger("agent.orchestrator")
        

    async def start_cycle(self, initial_task: str, max_iterations: int = MAX_ITERATIONS):
        # Try to restore previous session state instead of full reset
        persisted = {}
        try:
            if SESSION_STATE_FILE.exists():
                persisted = json.loads(SESSION_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        
        prev_iter = persisted.get("iteration", 0)  # restore even if was stopped
        
        if prev_iter and prev_iter > 0:
            # RESTORE: continue from where we left off
            self.current_iteration = prev_iter
            # Only override task if user explicitly provided a new one
            new_task = initial_task.strip() if initial_task.strip() != persisted.get("task", "").strip() else ""
            self.task = new_task or persisted.get("task", "")
            self.pending_external_inputs = persisted.get("pending_external_inputs", [])
            self.active_nodes = persisted.get("active_nodes", [])
            self.unresolved_items = persisted.get("unresolved", [])
            self.last_sleep_iteration = persisted.get("last_sleep_iteration", 0)
            self.consecutive_sleep_cycles = persisted.get("consecutive_sleep_cycles", 0)
            self.self_state = persisted.get("self_state", self._default_self_state())
            self.needs_state = persisted.get("needs", self._default_needs_state())
            self.survivability_state = persisted.get("survivability", self._default_survivability_state())
            self.last_metrics = persisted.get("metrics", self.last_metrics)
            self.last_sleep_memory_summary = persisted.get("persistent_memory", {}).get("sleep_summary", "")
            metacognition = persisted.get("metacognition", {})
            self.appraisal_ledger.load(metacognition.get("ledger", []))
            self.strategic_directive = str(metacognition.get("directive", ""))
            self.last_l3_iteration = int(metacognition.get("last_l3_iteration", 0))
            self.l3_review_count = int(metacognition.get("review_count", 0))
            self.phase_ledger.load(metacognition.get("phases", []))
            # Restore history so dashboard shows previous ticks
            prev_history = persisted.get("history", [])
            if prev_history:
                self.iteration_history = prev_history
        else:
            # FRESH START
            self.reset()
            self.task = initial_task.strip()
        
        self.is_running = True
        self.max_iterations = max_iterations
        self._persist_state()

        try:
            while self.is_running:
                while self.is_paused and self.is_running:
                    await asyncio.sleep(0.5)

                if not self.is_running:
                    break

                # Auto-pause once the requested tick budget is spent — reuses
                # the exact same is_paused flag /api/task/pause sets, so the
                # loop just sits in the wait-loop above instead of stopping.
                if self.current_iteration >= self.max_iterations and not self.is_paused:
                    self.is_paused = True
                    self.last_stop_reason = (
                        f"Auto-paused: reached max_iterations={self.max_iterations} "
                        f"at tick {self.current_iteration}."
                    )
                    self._persist_state()
                    continue

                self.current_iteration += 1

                # Poll environment for incoming messages (Telegram, FileBridge responses)
                try:
                    poll = getattr(self.environment_world, "poll_messages", None)
                    if callable(poll):
                        try:
                            msgs = poll(max_items=10)
                        except Exception:
                            msgs = []
                        for m in msgs:
                            # FileBridge response: extract actual answer text
                            if isinstance(m, dict) and "status" in m and "result" in m:
                                result = m["result"]
                                if isinstance(result, dict) and "payloads" in result:
                                    text = result["payloads"][0].get("text", str(result)[:300])
                                else:
                                    text = str(result)[:300]
                                summary = f"OpenClaw: {text[:200]}"
                                reason = "openclaw_response"
                                self.bridge_pending = False
                                self.bridge_last_response = text[:200]
                                print(f"📬 Bridge: OpenCode responded in {self.current_iteration - self.bridge_sent_tick} ticks")
                            # Telegram message
                            elif isinstance(m, dict) and "payload" in m:
                                payload = m["payload"]
                                text = payload.get("text") if isinstance(payload, dict) else str(payload)
                                summary = f"Telegram: {text[:120]}"
                                reason = "incoming_telegram"
                            else:
                                text = str(m)
                                summary = f"Message: {text[:120]}"
                                reason = "incoming_message"
                            sense_snapshot = {
                                "summary": summary,
                                "formatted": text,
                                "reason": reason,
                                "payload": m if isinstance(m, dict) else {"text": text},
                            }
                            self.sensory_buffer.append(sense_snapshot)
                            self.sensory_buffer = self.sensory_buffer[-20:]
                except Exception:
                    pass

                tick_prompt = self._build_tick_prompt()

                # Run cognitive agent with per-tick timeout and resilient error handling
                try:
                    raw_output = await asyncio.wait_for(self.cognitive_agent.process_input(tick_prompt), timeout=TICK_TIMEOUT_SEC)
                    parsed = parse_cognitive_output(raw_output)
                except asyncio.TimeoutError:
                    note = f"CognitiveAgent timeout on tick {self.current_iteration}"
                    await self._record_event(
                        self.current_iteration,
                        "Система",
                        note,
                        self._with_event_metadata(
                            {"thought": note, "thought_type": "error", "phase": "awake", "action": "CONTINUE", "visibility": "internal", "outward": ""},
                            "system",
                            self.last_metrics,
                        ),
                    )
                    parsed = {"thought": "<timeout>", "action": "CONTINUE"}
                except Exception as exc:
                    note = f"CognitiveAgent error on tick {self.current_iteration}: {str(exc)}"
                    await self._record_event(
                        self.current_iteration,
                        "Система",
                        note,
                        self._with_event_metadata(
                            {"thought": note, "thought_type": "error", "phase": "awake", "action": "CONTINUE", "visibility": "internal", "outward": ""},
                            "system",
                            self.last_metrics,
                        ),
                    )
                    parsed = {"thought": f"<error: {str(exc)}>", "action": "CONTINUE"}
                completion_requested = parsed.get("action") == "COMPLETE"
                if completion_requested:
                    self.completion_signals += 1
                    self.last_completion_signal = str(
                        parsed.get("reason", "Модель вважає, що поточний когнітивний вузол завершено.")
                    )
                metrics = self._update_cognitive_state(parsed)

                tensions = self.compute_tensions(parsed)
                await self._maybe_emit_ritual(tensions)

                world_result = await self._handle_environment_action(parsed)

                # ── L1: appraise the executed action against the commitment ──
                if world_result is not None:
                    await self._run_appraisal(parsed, world_result)

                # ── L3: periodic strategic review of the whole window ──
                await self._maybe_run_strategic_review()

                await self._maybe_emit_survivability_event(parsed)

                # Ensure the main per-tick record is persisted before continuing.
                # Using await here avoids a race where the orchestrator finishes
                # before background logging tasks have updated `iteration_history`.
                await self._record_event(
                    self.current_iteration,
                    "Потік",
                    raw_output,
                    self._with_event_metadata(parsed, "thought", metrics),
                )

                # ── Scribble to short-term scratch ──
                self.scratch.scribble(
                    tick=self.current_iteration,
                    thought=str(parsed.get("thought", "")),
                    thought_type=str(parsed.get("thought_type", "")),
                    action=str(parsed.get("action", "")),
                    outward=str(parsed.get("outward", "")),
                    wsl_result=self.last_world_result if parsed.get("action") == "ACT" else "",
                )

                if parsed.get("outward"):
                    self.last_outward_message = parsed["outward"]

                self._consume_acknowledged_external_inputs(parsed)

                if self._should_sense(parsed):
                    sense_snapshot = self._capture_console_snapshot(parsed.get("reason", "Need more signal."))
                    self.sensory_buffer.append(sense_snapshot)
                    self.sensory_buffer = self.sensory_buffer[-4:]
                    asyncio.create_task(self._record_event(
                        self.current_iteration,
                        "Сенсор",
                        sense_snapshot["formatted"],
                        self._with_event_metadata(
                            {
                                "thought": sense_snapshot["summary"],
                                "thought_type": "observation",
                                "action": "CONTINUE",
                                "reason": sense_snapshot["reason"],
                            },
                            "sense",
                            self.last_metrics,
                        ),
                    ))

                # Completion alone does not force sleep. Sleep only when
                # pressure is genuinely high (checked in _should_sleep below).
                # Previously this line forced light sleep on every COMPLETE signal,
                # which caused excessive consolidation cycles.

                slept_this_tick = False
                if self._should_sleep(parsed):
                    slept_this_tick = await self._run_sleep_cycle(parsed)

                if slept_this_tick:
                    self.consecutive_sleep_cycles += 1
                    self.last_sleep_iteration = self.current_iteration
                else:
                    self.consecutive_sleep_cycles = 0

                await asyncio.sleep(0.1)

            if not self.is_running:
                self.last_stop_reason = self.last_stop_reason or "Цикл зупинено вручну."
            elif self.last_completion_signal:
                self.last_stop_reason = (
                    f"Отримано сигнал завершення, але цикл продовжувався до ліміту. Останній сигнал: {self.last_completion_signal}"
                )
            else:
                self.last_stop_reason = self.last_stop_reason or "Цикл завершився без явної причини."

            final_result = {
                "success": True,
                "iterations": self.current_iteration,
                "history": self.iteration_history,
                "final_thought": self.iteration_history[-1]["parsed"] if self.iteration_history else None,
                "state": self.get_dashboard_stats(),
                "stop_reason": self.last_stop_reason,
            }

            if self.on_complete:
                await self.on_complete(final_result)

            self._persist_state()

            return final_result

        except Exception as exc:
            self.last_stop_reason = str(exc)
            error_result = {
                "success": False,
                "error": str(exc),
                "iterations": self.current_iteration,
                "history": self.iteration_history,
                "state": self.get_dashboard_stats(),
                "stop_reason": str(exc),
            }

            if self.on_complete:
                await self.on_complete(error_result)

            self._persist_state()

            return error_result

        finally:
            self.is_running = False
            self._persist_state()

    def stop_cycle(self):
        self.is_running = False

    def inject_external_context(self, information: str):
        if information.strip():
            self.pending_external_inputs.append(information.strip())

    def reset(self):
        self.cognitive_agent.reset()
        self.sleep_reflector.reset()
        self.iteration_history.clear()
        self.current_iteration = 0
        self.is_running = False
        self.is_paused = False
        self.task = ""
        self.pending_external_inputs.clear()
        self.recent_thoughts.clear()
        self.recent_thought_types.clear()
        self.recent_token_sets.clear()
        self.sensory_buffer.clear()
        self.sleep_memory_buffer.clear()
        self.sleep_archive.clear()
        self.active_nodes.clear()
        self.unresolved_items.clear()
        self.last_external_contact_iteration = 0
        self.last_sleep_summary = ""
        self.last_outward_message = ""
        self.last_stop_reason = ""
        self.last_completion_signal = ""
        self.completion_signals = 0
        self.last_sleep_iteration = -MIN_AWAKE_TICKS_BETWEEN_SLEEP
        self.consecutive_sleep_cycles = 0
        self.bridge_pending = False
        self.bridge_sent_tick = 0
        self.bridge_last_response = ""
        self.self_state = self._default_self_state()
        self.needs_state = self._default_needs_state()
        self.survivability_state = self._default_survivability_state()
        self.dominant_need_history.clear()
        self.stalled_need_ticks = 0
        self.last_success_iteration = 0
        self.last_persistent_recall = "- no persistent recall"
        self.last_sleep_memory_summary = "Aura sleep consolidation has not run yet."
        self.last_world_result = "No action-world loop has run yet."
        self.action_events = 0
        self.appraisal_ledger = AppraisalLedger()
        self.last_appraisal = ""
        self.strategic_directive = ""
        self.last_l3_iteration = 0
        self.l3_review_count = 0
        self.phase_ledger = PhaseLedger(PHASE_LEDGER_FILE)
        self.recent_verified_facts = []
        self.last_metrics = {
            "novelty": 1.0,
            "repetition": 0.0,
            "uncertainty": 0.0,
            "context_load": 0.0,
            "sleep_pressure": 0.0,
        }
        self._persist_state()

    def get_conversation_summary(self) -> str:
        summary = []
        for entry in self.iteration_history:
            summary.append(f"\n{'=' * 60}")
            summary.append(f"Такт #{entry['iteration']} - {entry['agent']}")
            summary.append(f"{'=' * 60}")
            summary.append(entry["raw_output"])

        return "\n".join(summary)

    def get_dashboard_stats(self) -> Dict[str, object]:
        # Single-pass histogram over iteration_history (was 4 separate O(n) passes)
        thought_events = 0
        sense_events = 0
        sleep_events = 0
        visible_events = 0
        for entry in self.iteration_history:
            p = entry["parsed"]
            kind = p.get("event_kind")
            if kind == "thought":
                thought_events += 1
            elif kind == "sense":
                sense_events += 1
            elif kind == "sleep":
                sleep_events += 1
            if p.get("visibility") == "external":
                visible_events += 1
        current_phase = self.iteration_history[-1]["parsed"].get("phase", "awake") if self.iteration_history else "idle"

        return {
            "total_thoughts": thought_events,
            "total_questions": len(self.unresolved_items),
            "agents_interaction": sense_events,
            "thoughts": thought_events,
            "senses": sense_events,
            "sleep_events": sleep_events,
            "visible_messages": visible_events,
            "active_nodes": len(self.active_nodes),
            "unresolved": len(self.unresolved_items),
            "memory_items": len(self.sleep_memory_buffer),
            "action_events": self.action_events,
            "last_outward": self.last_outward_message,
            "current_phase": current_phase,
            "needs": self.needs_state,
            "survivability": self.survivability_state,
            "bridge": {
                "pending": self.bridge_pending,
                "sent_tick": self.bridge_sent_tick,
                "current_tick": self.current_iteration,
                "last_response": self.bridge_last_response,
            },
            "stop_reason": self.last_stop_reason,
            "metrics": self.last_metrics,
            "self_state": self.self_state,
            "persistent_memory": {
                "stats": self.memory_service.get_stats(),
            },
            "scratch": {
                "count": self.scratch.count(),
            },
            "metacognition": {
                "last_appraisal": self.last_appraisal,
                "directive": self.strategic_directive,
                "review_count": self.l3_review_count,
                "ledger_size": self.appraisal_ledger.count(),
                "window_directions": self.appraisal_ledger.summary_block(
                    since_tick=max(0, self.last_l3_iteration)
                ),
            },
            "phases": {
                "count": self.phase_ledger.count(),
                "verified": self.phase_ledger.summary_block(),
            },
            "skills": {
                "count": self.skills.count(),
                "names": self.skills.names()[:20],
            },
            "memory_graph": self.memory_graph.stats(),
            "environment": self.environment_world.get_status(self.last_world_result),
        }

    async def _record_event(self, iteration: int, agent_name: str, output: str, parsed_data: Dict):
        entry = {
            "iteration": iteration,
            "agent": agent_name,
            "raw_output": output,
            "parsed": parsed_data,
        }
        # persist to in-memory history and verbose log
        try:
            self.logger.debug("_record_event: iteration=%s agent=%s parsed=%s", iteration, agent_name, parsed_data)
            self.logger.debug("_record_event raw_output: %s", output[:2000])
        except Exception:
            pass
        self.iteration_history.append(entry)
        # Bound RAM: full history lives in the append-only session_history.log
        if len(self.iteration_history) > IN_MEMORY_HISTORY_LIMIT:
            self.iteration_history = self.iteration_history[-IN_MEMORY_HISTORY_LIMIT:]

        if self.on_iteration:
            try:
                await self.on_iteration(iteration, agent_name, output, parsed_data)
            except Exception as cb_exc:
                # Do not let a UI callback error abort the orchestrator loop;
                # log and continue. Callback errors (e.g., console encoding)
                # should not stop the cognitive cycle.
                try:
                    self.logger.exception("on_iteration callback failed: %s", cb_exc)
                except Exception:
                    pass

        self._persist_state()

    def _build_tick_prompt(self) -> str:
        external_inputs = self.pending_external_inputs[:2]

        recent_stream = "\n".join(
            f"- {thought}" for thought in self.recent_thoughts[-5:]
        ) or "- no prior thought stream"
        recent_senses = "\n".join(
            f"- {snapshot['summary']}" for snapshot in self.sensory_buffer[-2:]
        ) or "- no recent sensory snapshot"
        memory_cues = "\n".join(
            f"- {memory['summary']}" for memory in self.sleep_memory_buffer[-4:]
        ) or "- sleep buffer is empty"
        user_inputs = "\n".join(f"- {item}" for item in external_inputs) or "- none"
        active_nodes = "\n".join(f"- {item}" for item in self.active_nodes) or "- none"
        unresolved = "\n".join(f"- {item}" for item in self.unresolved_items) or "- none"
        loop_alert = self._build_loop_alert()
        phase_evidence_hint = self._build_phase_evidence_hint()
        priority_input = external_inputs[0] if external_inputs else "none"
        ticks_since_sleep = self.current_iteration - self.last_sleep_iteration
        self_state_block = self._format_self_state_block(self.self_state)
        needs_block = self._format_needs_block(self.needs_state)
        survivability_block = self._format_survivability_block(self.survivability_state)
        aura_recall = self.memory_service.recall_for_tick(
            self.task,
            self.active_nodes,
            self.unresolved_items,
            self.self_state,
            self.pending_external_inputs,
            top_k=MEMPALACE_RECALL_TOP_K,
        )
        self.last_persistent_recall = aura_recall["text"]
        # MemPalace L0+L1 wake-up (identity + essential story)
        persistent_identity = self.memory_service.get_identity() if hasattr(self.memory_service, 'get_identity') else ""
        environment_context = self.environment_world.build_prompt_context(
            iteration=self.current_iteration,
            max_iterations=self.max_iterations,
            task=self.task,
            active_nodes=self.active_nodes,
            unresolved_items=self.unresolved_items,
            sleep_memory_buffer=self.sleep_memory_buffer,
            last_outward_message=self.last_outward_message,
            last_sleep_summary=self.last_sleep_summary,
            last_metrics=self.last_metrics,
            persistent_memory={
                "recall": self.last_persistent_recall,
                "sleep_summary": self.last_sleep_memory_summary,
                "stats": self.memory_service.get_stats(),
            },
        )

        session_handoff = ""
        if self.current_iteration == 1 and self.last_sleep_memory_summary and "has not run yet" not in str(self.last_sleep_memory_summary):
            # Load session context file if it exists
            context_file = BASE_DIR.parent / "SESSION_CONTEXT.txt"
            context_text = ""
            if context_file.exists():
                context_text = context_file.read_text(encoding="utf-8")
            
            working_recall = self.memory_service.recall_for_tick(
                "session handoff existing projects files strategies tools assets working",
                [], [], {},
                [],
                top_k=8,
            )
            session_handoff = "[SESSION_HANDOFF]\nYou are resuming. Here is what you had before:\n\n"
            if context_text:
                session_handoff += "YOUR ASSETS:\n" + context_text + "\n"
            session_handoff += "LAST SESSION: " + str(self.last_sleep_memory_summary) + "\n\n"
            session_handoff += "FROM MEMORY:\n" + str(working_recall['text']) + "\n\n"
            session_handoff += "Look in ~/crypto/ and ~/ for your scripts and data.\nDo NOT rebuild -- integrate with what exists.\n[/SESSION_HANDOFF]\n"

        return f"""[COGNITIVE_CONTEXT]
TASK: {self.task}
TICK: {self.current_iteration}/{self.max_iterations}
PROMPT_MODE: {self.prompt_mode}
LAST_SLEEP_SUMMARY: {self.last_sleep_summary or 'none'}

[METRICS]
NOVELTY: {self.last_metrics['novelty']:.2f}
REPETITION: {self.last_metrics['repetition']:.2f}
UNCERTAINTY: {self.last_metrics['uncertainty']:.2f}
CONTEXT_LOAD: {self.last_metrics['context_load']:.2f}
SLEEP_PRESSURE: {self.last_metrics['sleep_pressure']:.2f}
[/METRICS]

[ACTIVE_NODES]
{active_nodes}
[/ACTIVE_NODES]

[UNRESOLVED]
{unresolved}
[/UNRESOLVED]

[RECENT_STREAM]
{recent_stream}
[/RECENT_STREAM]

[SENSORY_BUFFER]
{recent_senses}
[/SENSORY_BUFFER]

[SCRATCH_RECALL]
{self.scratch.recall_recent()}
[/SCRATCH_RECALL]

[SLEEP_BUFFER]
{memory_cues}
[/SLEEP_BUFFER]

[SELF_STATE]
{self_state_block}
[/SELF_STATE]

[NEEDS]
{needs_block}
[/NEEDS]

[SURVIVABILITY]
{survivability_block}
[/SURVIVABILITY]

[LAST_APPRAISAL]
{self.last_appraisal or '- no action appraised yet'}
[/LAST_APPRAISAL]

[STRATEGIC_DIRECTIVE]
{self.strategic_directive or '- no strategic review yet'}
[/STRATEGIC_DIRECTIVE]

[VERIFIED_PHASES]
{self.phase_ledger.summary_block()}
[/VERIFIED_PHASES]

[SKILLS]
{self.skills.format_block(f"{self.task[:200]} {self.self_state.get('commitment', '')} {' '.join(self.active_nodes)}", top_k=SKILLS_RECALL_TOP_K)}
[/SKILLS]

[ASSOCIATIVE_RECALL]
{self.memory_graph.format_block(f"{self.self_state.get('commitment', '')} {' '.join(self.active_nodes)} {' '.join(self.unresolved_items[:2])}", top_k=GRAPH_RECALL_TOP_K)}
[/ASSOCIATIVE_RECALL]

[PERSISTENT_RECALL]
QUERY: {aura_recall['query'] or 'none'}
{aura_recall['text']}
[/PERSISTENT_RECALL]

[IDENTITY]
{persistent_identity or 'No persistent identity configured.'}
[/IDENTITY]

{session_handoff}
{environment_context}

[USER_INJECTIONS]
{user_inputs}
[/USER_INJECTIONS]

[CONTROL_HINTS]
PRIORITY_USER_INPUT: {priority_input}
USER_INPUT_PENDING: {'yes' if external_inputs else 'no'}
TICKS_SINCE_LAST_SLEEP: {ticks_since_sleep}
CONSECUTIVE_SLEEP_CYCLES: {self.consecutive_sleep_cycles}
LOOP_ALERT: {loop_alert}
BRIDGE_STATUS: {'WAITING (sent tick '+str(self.bridge_sent_tick)+', '+str(self.current_iteration - self.bridge_sent_tick)+' ticks ago)' if self.bridge_pending else 'idle'}
PHASE_EVIDENCE_AVAILABLE: {phase_evidence_hint}
- If USER_INPUT_PENDING is yes, address PRIORITY_USER_INPUT explicitly in THOUGHT or OUTWARD.
- STRATEGIC_DIRECTIVE is binding: align your INTENTION and ACTION with it. If you believe it is wrong, say why in THOUGHT — the next strategic review will weigh your objection.
- VERIFIED_PHASES lists work the code has confirmed complete — do not redo it. A phase you believe is done but is NOT listed here has not actually been verified, regardless of what you wrote in an OUTWARD message.
- If PHASE_EVIDENCE_AVAILABLE is not none, you already have real cross-checked facts from those directions sitting unused. A written claim document is NOT how you bank that — it only counts once ONE tick sets DIRECTION to phase_complete:<phase_name>:<dir1>|<dir2>|... and cites >=2 EVIDENCE tokens. Those tokens can point at facts from THIS tick or from the recent ticks named in PHASE_EVIDENCE_AVAILABLE — they do not have to come from the same command. Writing a human-readable summary afterward is still fine and encouraged, but it is a SEPARATE action from the claim, not a substitute for it.
- SKILLS are proven recipes from past cycles. When one matches your intention, apply its RECIPE directly instead of rediscovering the method.
- ASSOCIATIVE_RECALL is your long-term belief graph. Entries marked ⚠ DISPUTED or SUPERSEDED are refuted legends — never build on them. Entries marked stale must be re-verified before use.
- If LAST_APPRAISAL verdict is failed, do not repeat that action unchanged — change the approach or the direction.
- If LOOP_ALERT is not none, do not repeat the last failed intention.
- If BRIDGE_STATUS is WAITING for 10+ ticks, the response may be lost. For complex coding tasks, OpenCode can take minutes — be patient.
- Do not sleep again immediately after awakening unless pressure is critical.
- LONG JOBS: anything needing more than 60s (collectors, scanners, paper traders) must run as a background job: TARGET: job_start, COMMAND: '<job_name> <shell command>'. Jobs SURVIVE sleep, log to ~/jobs/<job_name>.log. Check with TARGET: job_status (COMMAND: '<job_name>' optional). Stop with TARGET: job_stop, COMMAND: '<job_name>'. Do NOT use raw nohup — it dies when the WSL VM idles out.
- For a single execute_wsl command that needs 60-300s, add TIMEOUT: <seconds> to the ACTION block.
- File system state persists across sleep. Background JOBS persist too; plain processes do not.
- If SURVIVABILITY STATUS is degraded or critical, change strategy immediately.
- If SURVIVABILITY INTERVENTION mentions repair or external contact, follow it instead of continuing passive reflection.
- SHELL TIP: write_file accepts RAW TEXT. PATH FIRST: `/home/morion/s.py import sys\nprint(42)`. Works for any complexity. No base64, no heredoc.
- DELEGATION: Use TARGET: analyze/generate_code/debug/refactor/etc to delegate to OpenCode. OpenCode starts in /home/morion/ — it can read/write all your files there. Still prefer taking its text output and writing via write_file for reliability.
- WSL OUTPUT: execute_wsl stdout is truncated at 2000 chars. For large outputs, redirect to file (`ls -la > /tmp/out.txt`) then read with `cat /tmp/out.txt` on next tick, or use write_file to read it.
[/CONTROL_HINTS]

Produce the next cognitive tick.
[/COGNITIVE_CONTEXT]"""

    def _update_cognitive_state(self, parsed: Dict[str, object]) -> Dict[str, float]:
        previous_needs_state = dict(self.needs_state)
        previous_dominant_need = str(self.self_state.get("dominant_need", "orientation"))
        thought = str(parsed.get("thought", "")).strip()
        if thought:
            self.recent_thoughts.append(thought)
            self.recent_thoughts = self.recent_thoughts[-12:]

        thought_type = str(parsed.get("thought_type", "observation")).strip().lower()
        if thought_type:
            self.recent_thought_types.append(thought_type)
            self.recent_thought_types = self.recent_thought_types[-12:]

        token_set = set(re.findall(r"\w+", thought.lower()))
        novelty = self._estimate_novelty(token_set)
        repetition = round(1.0 - novelty, 2)

        self.recent_token_sets.append(token_set)
        self.recent_token_sets = self.recent_token_sets[-12:]

        self.active_nodes = self._merge_ranked_lists(self.active_nodes, parsed.get("active_nodes", []), MAX_ACTIVE_NODES)
        self.unresolved_items = self._merge_ranked_lists(self.unresolved_items, parsed.get("unresolved", []), MAX_UNRESOLVED_ITEMS)
        self._store_memory_candidates(parsed.get("memory_candidates", []), thought)

        uncertainty_raw = len(parsed.get("unresolved", []))
        if parsed.get("sense_request"):
            uncertainty_raw += 1
        if parsed.get("thought_type") in {"hypothesis", "self-monitoring", "sleep-signal"}:
            uncertainty_raw += 1
        uncertainty = round(min(1.0, uncertainty_raw / 4), 2)

        context_load = round(min(1.0, (self.current_iteration - self.last_sleep_iteration) / 50), 2)
        sleep_pressure = round(min(1.0, 0.4 * context_load + 0.35 * repetition + 0.25 * uncertainty), 2)

        self.last_metrics = {
            "novelty": round(novelty, 2),
            "repetition": repetition,
            "uncertainty": uncertainty,
            "context_load": context_load,
            "sleep_pressure": sleep_pressure,
        }

        if parsed.get("outward") or parsed.get("visibility") == "external" or parsed.get("action") == "SENSE":
            self.last_external_contact_iteration = self.current_iteration

        self.needs_state = self._compute_needs_state(parsed)
        self.self_state = self._compute_self_state(parsed)
        self._update_survivability_state(parsed, previous_needs_state, previous_dominant_need)
        return self.last_metrics

    def compute_tensions(self, parsed: Dict[str, object]) -> Dict[str, float]:
        """Compute tension values for each need against a higher-order reference.

        Returns a dict of need -> tension where tension is in [0,1].
        """
        tensions = {}
        try:
            for need, value in self.needs_state.items():
                try:
                    current = float(value)
                except Exception:
                    current = 0.0
                ref = self.higher_reference.get_reference(self.task, need)
                ideal = float(ref.get("ideal", 0.6))
                # tension = weight * distance(current, ideal)
                tension = abs(current - ideal)
                # amplify by current need magnitude so low needs do not create noise
                tension = min(1.0, tension * (0.6 + 0.8 * current))
                tensions[need] = round(tension, 3)

            # update orchestrator-level tension metric
            max_tension = max(tensions.values()) if tensions else 0.0
            self.self_state["tension"] = round(max_tension, 2)
        except Exception:
            tensions = {k: 0.0 for k in self.needs_state}

        return tensions

    async def _maybe_emit_ritual(self, tensions: Dict[str, float]):
        """Emit a ritual-system event when tensions cross thresholds."""
        if not tensions:
            return
        max_need, max_val = max(tensions.items(), key=lambda kv: kv[1])
        # Emit a lightweight system event if tension is high
        if max_val >= 0.75:
            note = f"Ritual requested for need {max_need} (tension={max_val:.2f})"
            # record initial ritual system note
            asyncio.create_task(self._record_event(
                self.current_iteration,
                "Система",
                note,
                self._with_event_metadata(
                    {
                        "thought": note,
                        "thought_type": "ritual",
                        "phase": "awake",
                        "action": "CONTINUE",
                        "reason": "Higher-order tension threshold crossed",
                        "visibility": "internal",
                        "outward": "",
                    },
                    "system",
                    self.last_metrics,
                ),
            ))

            # perform intentional alignment ritual via SleepReflectorAgent
            try:
                ritual_result = await self.sleep_reflector.perform_intentional_alignment(
                    tensions, self.self_state, self.needs_state, self.task
                )
            except Exception as exc:
                ritual_result = {"confession": f"ritual failed: {str(exc)}", "intent": {}, "raw": ""}

            # record confession
            confession_text = ritual_result.get("confession") or "no confession"
            asyncio.create_task(self._record_event(
                self.current_iteration,
                "Ритуал",
                confession_text,
                self._with_event_metadata(
                    {
                        "thought": confession_text,
                        "thought_type": "confession",
                        "phase": "awake",
                        "action": "CONTINUE",
                        "reason": "intentional alignment generated",
                        "visibility": "internal",
                        "outward": "",
                        "ritual_raw": ritual_result.get("raw", ""),
                        "higher_reference": ritual_result.get("higher_reference", {}),
                    },
                    "ritual",
                    self.last_metrics,
                ),
            ))

            # record intent
            intent = ritual_result.get("intent", {}) or {}
            intent_text = ritual_result.get("intent_text") or f"action: {intent.get('action','none')}"
            asyncio.create_task(self._record_event(
                self.current_iteration,
                "Намір",
                intent_text,
                self._with_event_metadata(
                    {
                        "thought": intent_text,
                        "thought_type": "intention",
                        "phase": "awake",
                        "action": "ACT" if intent.get("action", "").upper() == "ACT" else "CONTINUE",
                        "reason": "intent from ritual",
                        "visibility": "internal",
                        "outward": "",
                        "intent_meta": intent,
                    },
                    "action",
                    self.last_metrics,
                ),
            ))

            # ritual-produced intent handled immediately (no approval queue)

    def _default_self_state(self) -> Dict[str, object]:
        return {
            "identity": "continuous cognitive stream",
            "current_mode": "exploration",
            "dominant_need": "orientation",
            "tension": 0.35,
            "commitment": "stabilize the first meaningful step",
            "recent_failure_pattern": "none",
        }

    def _default_needs_state(self) -> Dict[str, float]:
        return {
            "coherence": 0.2,
            "novelty": 0.2,
            "agency": 0.2,
            "continuity": 0.2,
            "orientation": 0.3,
            "relation": 0.1,
            "integration": 0.2,
        }

    def _default_survivability_state(self) -> Dict[str, object]:
        return {
            "status": "stable",
            "risk": 0.0,
            "dominant_need": "orientation",
            "dominant_need_delta": 0.0,
            "stalled_ticks": 0,
            "last_success_tick": 0,
            "intervention": "none",
            "notes": "system is stable",
        }

    def _compute_needs_state(self, parsed: Dict[str, object]) -> Dict[str, float]:
        pending_inputs = min(1.0, len(self.pending_external_inputs) / 2)
        active_node_load = min(1.0, len(self.active_nodes) / max(1, MAX_ACTIVE_NODES))
        unresolved_load = min(1.0, len(self.unresolved_items) / max(1, MAX_UNRESOLVED_ITEMS))
        ticks_since_contact = self.current_iteration - self.last_external_contact_iteration
        contact_gap = min(1.0, ticks_since_contact / 6) if self.current_iteration else 0.0
        task_blur = 0.75 if len(self.task.split()) <= 3 else 0.35
        passive_ratio = self._passive_reflection_ratio()
        failure_score = self._failure_pattern_score()
        memory_pressure = min(1.0, len(self.sleep_memory_buffer) / max(1, LONG_TERM_MEMORY_LIMIT))

        computed = {
            "coherence": self._clamp(0.45 * self.last_metrics["repetition"] + 0.35 * self.last_metrics["uncertainty"] + 0.20 * failure_score),
            "novelty": self._clamp(0.70 * self.last_metrics["repetition"] + 0.30 * (1.0 - self.last_metrics["novelty"])),
            "agency": self._clamp(0.45 * passive_ratio + 0.30 * failure_score + 0.25 * pending_inputs),
            "continuity": self._clamp(0.45 * memory_pressure + 0.30 * unresolved_load + 0.25 * min(1.0, len(self.recent_thoughts) / 12)),
            "orientation": self._clamp(0.55 * task_blur + 0.25 * self.last_metrics["uncertainty"] + 0.20 * failure_score),
            "relation": self._clamp(0.55 * pending_inputs + 0.45 * contact_gap),
            "integration": self._clamp(0.40 * self.last_metrics["sleep_pressure"] + 0.30 * active_node_load + 0.30 * unresolved_load),
        }

        parsed_needs = parsed.get("needs", {}) if isinstance(parsed.get("needs"), dict) else {}
        for key, value in parsed_needs.items():
            if key in computed:
                computed[key] = self._blend(computed[key], self._safe_float(value, computed[key]))

        return {key: round(value, 2) for key, value in computed.items()}

    def _compute_self_state(self, parsed: Dict[str, object]) -> Dict[str, object]:
        dominant_need = max(self.needs_state, key=self.needs_state.get)
        failure_pattern = self._describe_failure_pattern()
        commitment = self._derive_commitment(parsed, dominant_need)

        state = {
            "identity": "autonomous cognitive stream" if self.current_iteration > 1 else "emergent cognitive stream",
            "current_mode": self._mode_from_need(dominant_need, parsed),
            "dominant_need": dominant_need,
            "tension": round(max(self.needs_state.values()), 2),
            "commitment": commitment,
            "recent_failure_pattern": failure_pattern,
        }

        parsed_state = parsed.get("self_state", {}) if isinstance(parsed.get("self_state"), dict) else {}
        if parsed_state.get("identity"):
            state["identity"] = parsed_state["identity"]
        if parsed_state.get("current_mode"):
            state["current_mode"] = parsed_state["current_mode"]
        if parsed_state.get("dominant_need") in self.needs_state:
            state["dominant_need"] = parsed_state["dominant_need"]
        if parsed_state.get("commitment"):
            state["commitment"] = parsed_state["commitment"]
        if parsed_state.get("recent_failure_pattern"):
            state["recent_failure_pattern"] = parsed_state["recent_failure_pattern"]
        if parsed_state.get("tension"):
            state["tension"] = round(self._blend(state["tension"], self._safe_float(parsed_state["tension"], state["tension"])), 2)

        return state

    def _derive_commitment(self, parsed: Dict[str, object], dominant_need: str) -> str:
        parsed_state = parsed.get("self_state", {}) if isinstance(parsed.get("self_state"), dict) else {}
        if parsed_state.get("commitment"):
            return str(parsed_state["commitment"])

        thought = str(parsed.get("thought", "")).strip()
        if parsed.get("thought_type") in {"intention", "commitment", "outreach", "integration", "repair"} and thought:
            return thought[:140]

        fallback = {
            "relation": "respond to the oldest external signal",
            "integration": "compress active tension into a smaller working set",
            "orientation": "restate the task in operational terms",
            "agency": "choose an action that changes state rather than narrates it",
            "novelty": "seek a genuinely new angle or signal",
            "coherence": "repair contradictions and repeated failed loops",
            "continuity": "preserve what matters across the next transition",
        }
        return fallback.get(dominant_need, "stabilize the next meaningful step")

    def _update_survivability_state(self, parsed: Dict[str, object], previous_needs: Dict[str, float], previous_dominant_need: str):
        dominant_need = str(self.self_state.get("dominant_need", "orientation"))
        current_need_value = self.needs_state.get(dominant_need, 0.0)
        previous_need_value = previous_needs.get(dominant_need, current_need_value)
        dominant_need_delta = round(previous_need_value - current_need_value, 2)

        strategy_shift = self._is_strategy_shift(parsed)
        if dominant_need_delta >= NEED_RECOVERY_TARGET:
            self.stalled_need_ticks = 0
            self.last_success_iteration = self.current_iteration
        elif dominant_need == previous_dominant_need and not strategy_shift:
            self.stalled_need_ticks += 1
        elif dominant_need == previous_dominant_need and dominant_need_delta <= 0:
            self.stalled_need_ticks += 1
        else:
            self.stalled_need_ticks = max(0, self.stalled_need_ticks - 1)

        self.dominant_need_history.append(dominant_need)
        self.dominant_need_history = self.dominant_need_history[-12:]

        loop_alert = self._build_loop_alert()
        loop_penalty = 1.0 if loop_alert != "none" else 0.0
        pending_external_penalty = 1.0 if self.pending_external_inputs else 0.0
        stall_ratio = min(1.0, self.stalled_need_ticks / max(1, SURVIVABILITY_CRITICAL_LIMIT))
        risk = self._clamp(
            0.40 * stall_ratio
            + 0.25 * self.last_metrics["sleep_pressure"]
            + 0.20 * loop_penalty
            + 0.15 * pending_external_penalty
        )

        if self.stalled_need_ticks >= SURVIVABILITY_CRITICAL_LIMIT or risk >= 0.80:
            status = "critical"
        elif self.stalled_need_ticks >= SURVIVABILITY_STALL_LIMIT or risk >= 0.55:
            status = "degraded"
        else:
            status = "stable"

        intervention = self._choose_survivability_intervention(status, dominant_need)
        notes = self._describe_survivability_notes(status, dominant_need, dominant_need_delta, loop_alert)

        self.survivability_state = {
            "status": status,
            "risk": round(risk, 2),
            "dominant_need": dominant_need,
            "dominant_need_delta": dominant_need_delta,
            "stalled_ticks": self.stalled_need_ticks,
            "last_success_tick": self.last_success_iteration,
            "intervention": intervention,
            "notes": notes,
        }

    def _is_strategy_shift(self, parsed: Dict[str, object]) -> bool:
        return bool(
            parsed.get("thought_type") in {"repair", "integration", "outreach", "commitment", "observation"}
            or parsed.get("action") in {"SENSE", "SLEEP"}
            or parsed.get("visibility") == "external"
        )

    def _choose_survivability_intervention(self, status: str, dominant_need: str) -> str:
        if status == "critical" and self.pending_external_inputs:
            return "address external input before more introspection"
        if status == "critical" and dominant_need in {"coherence", "integration"}:
            return "enter repair mode and compress the working set"
        if status == "critical":
            return "change strategy immediately; prefer repair, outreach, or sensing"
        if status == "degraded" and dominant_need == "relation":
            return "increase outward contact and reduce internal looping"
        if status == "degraded":
            return "do not repeat the same tactic; choose a new mode"
        return "none"

    def _describe_survivability_notes(self, status: str, dominant_need: str, delta: float, loop_alert: str) -> str:
        if status == "stable":
            return f"dominant need {dominant_need} is still manageable"
        if loop_alert != "none":
            return f"{loop_alert}; dominant need delta={delta:.2f}"
        if delta < NEED_RECOVERY_TARGET:
            return f"dominant need {dominant_need} is not decreasing fast enough"
        return f"survivability pressure increased around {dominant_need}"

    def _format_survivability_block(self, survivability: Dict[str, object]) -> str:
        return "\n".join([
            f"STATUS: {survivability.get('status', 'stable')}",
            f"RISK: {self._safe_float(survivability.get('risk', 0.0), 0.0):.2f}",
            f"DOMINANT_NEED: {survivability.get('dominant_need', 'orientation')}",
            f"DOMINANT_NEED_DELTA: {self._safe_float(survivability.get('dominant_need_delta', 0.0), 0.0):.2f}",
            f"STALLED_TICKS: {int(survivability.get('stalled_ticks', 0))}",
            f"LAST_SUCCESS_TICK: {int(survivability.get('last_success_tick', 0))}",
            f"INTERVENTION: {survivability.get('intervention', 'none')}",
            f"NOTES: {survivability.get('notes', 'system is stable')}",
        ])

    async def _maybe_emit_survivability_event(self, parsed: Dict[str, object]):
        status = str(self.survivability_state.get("status", "stable"))
        if status == "stable":
            return

        if self.iteration_history:
            last_event = self.iteration_history[-1]
            if last_event["agent"] == "Система" and last_event["parsed"].get("survivability", {}).get("status") == status:
                if last_event["iteration"] == self.current_iteration:
                    return

        note = (
            f"Survivability {status}: {self.survivability_state.get('notes', 'none')}. "
            f"Intervention: {self.survivability_state.get('intervention', 'none')}."
        )
        await self._record_event(
            self.current_iteration,
            "Система",
            note,
            self._with_event_metadata(
                {
                    "thought": note,
                    "thought_type": "repair",
                    "phase": parsed.get("phase", "awake"),
                    "action": "CONTINUE",
                    "reason": "Survivability guardrail triggered.",
                    "visibility": "internal",
                    "outward": "",
                },
                "system",
                self.last_metrics,
            ),
        )

    def _mode_from_need(self, dominant_need: str, parsed: Dict[str, object]) -> str:
        if parsed.get("action") == "SLEEP" or parsed.get("sleep") in {"light", "deep"}:
            return "rest"

        mapping = {
            "relation": "outreach",
            "agency": "outreach",
            "integration": "integration",
            "coherence": "integration",
            "continuity": "reflection",
            "orientation": "reflection",
            "novelty": "exploration",
        }
        return mapping.get(dominant_need, "exploration")

    def _passive_reflection_ratio(self) -> float:
        if not self.recent_thought_types:
            return 0.0

        passive_types = {"self-monitoring", "hypothesis", "intention", "memory", "appraisal"}
        passive_count = sum(1 for item in self.recent_thought_types[-5:] if item in passive_types)
        return passive_count / min(5, len(self.recent_thought_types))

    def _failure_pattern_score(self) -> float:
        return min(1.0, 0.55 * self.consecutive_sleep_cycles + 0.45 * (1.0 if self._build_loop_alert() != "none" else 0.0))

    def _describe_failure_pattern(self) -> str:
        loop_alert = self._build_loop_alert()
        if loop_alert != "none":
            return loop_alert
        if self.pending_external_inputs:
            return "external signal waiting for direct response"
        return "none"

    def _format_self_state_block(self, state: Dict[str, object]) -> str:
        return "\n".join([
            f"IDENTITY: {state.get('identity', 'continuous cognitive stream')}",
            f"CURRENT_MODE: {state.get('current_mode', 'exploration')}",
            f"DOMINANT_NEED: {state.get('dominant_need', 'orientation')}",
            f"TENSION: {self._safe_float(state.get('tension', 0.35), 0.35):.2f}",
            f"COMMITMENT: {state.get('commitment', 'stabilize the next meaningful step')}",
            f"RECENT_FAILURE_PATTERN: {state.get('recent_failure_pattern', 'none')}",
        ])

    def _format_needs_block(self, needs: Dict[str, float]) -> str:
        return "\n".join([
            f"COHERENCE: {needs.get('coherence', 0.0):.2f}",
            f"NOVELTY: {needs.get('novelty', 0.0):.2f}",
            f"AGENCY: {needs.get('agency', 0.0):.2f}",
            f"CONTINUITY: {needs.get('continuity', 0.0):.2f}",
            f"ORIENTATION: {needs.get('orientation', 0.0):.2f}",
            f"RELATION: {needs.get('relation', 0.0):.2f}",
            f"INTEGRATION: {needs.get('integration', 0.0):.2f}",
        ])

    def _safe_float(self, value: object, fallback: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return fallback

    def _blend(self, computed: float, reported: float) -> float:
        return self._clamp((computed * 0.65) + (reported * 0.35))

    def _clamp(self, value: float) -> float:
        return max(0.0, min(1.0, value))

    def _estimate_novelty(self, current_tokens: set) -> float:
        if not current_tokens or not self.recent_token_sets:
            return 1.0

        similarities = []
        for previous_tokens in self.recent_token_sets[-5:]:
            union = current_tokens | previous_tokens
            if not union:
                continue
            similarities.append(len(current_tokens & previous_tokens) / len(union))

        if not similarities:
            return 1.0

        return max(0.0, 1.0 - (sum(similarities) / len(similarities)))

    def _merge_ranked_lists(self, existing: List[str], incoming: List[str], limit: int) -> List[str]:
        merged = []
        seen = set()

        for item in incoming + existing:
            normalized = item.strip().lower()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            merged.append(item.strip())
            if len(merged) >= limit:
                break

        return merged

    def _build_loop_alert(self) -> str:
        if len(self.recent_thoughts) < 3:
            return "none"

        latest = self.recent_thoughts[-1]
        similarities = [
            self._text_similarity(latest, previous)
            for previous in self.recent_thoughts[-3:-1]
        ]

        if self.consecutive_sleep_cycles >= 2:
            return "repeated sleep cycle detected"
        if len(self.recent_thought_types) >= 3 and len(set(self.recent_thought_types[-3:])) == 1:
            return f"repeated {self.recent_thought_types[-1]} pattern detected"
        if similarities and min(similarities) >= 0.72:
            return "recent thoughts are semantically repetitive"
        if self.last_metrics["repetition"] >= 0.72:
            return "high repetition detected"
        return "none"

    def _build_phase_evidence_hint(self) -> str:
        """Surface unused phase-completion evidence directly, instead of
        relying on the model to remember the mechanism exists. Built from
        recent_verified_facts every tick — live, not one-shot — so it stays
        visible for as long as the evidence sits uncited, however many ticks
        that takes (the real failure observed: a genuine audit ran, a claim
        document followed 3 ticks later, and the two were never connected)."""
        cache = self.recent_verified_facts
        if len(cache) < 2:
            return "none"
        distinct_directions = sorted({entry["direction"] for entry in cache if entry.get("direction")})
        if len(distinct_directions) < 2:
            return "none"
        tick_list = ", ".join(f"tick {entry['tick']}" for entry in cache[-4:])
        return (
            f"{len(cache)} recently-verified facts across {len(distinct_directions)} directions "
            f"({'; '.join(distinct_directions)}) are sitting unused from {tick_list}"
            + (", etc" if len(cache) > 4 else "")
        )

    def _consume_acknowledged_external_inputs(self, parsed: Dict[str, object]):
        if not self.pending_external_inputs:
            return

        searchable_parts = [
            str(parsed.get("thought", "")),
            str(parsed.get("outward", "")),
            " ".join(parsed.get("active_nodes", [])),
            " ".join(parsed.get("unresolved", [])),
        ]
        combined = " ".join(part for part in searchable_parts if part).strip()
        if not combined:
            return

        remaining = []
        for item in self.pending_external_inputs:
            if self._acknowledges_external_input(item, combined):
                self.last_external_contact_iteration = self.current_iteration
                continue
            remaining.append(item)

        self.pending_external_inputs = remaining

    def _acknowledges_external_input(self, external_input: str, combined_output: str) -> bool:
        similarity = self._text_similarity(external_input, combined_output)
        input_roots = self._token_roots(external_input)
        output_roots = self._token_roots(combined_output)
        overlap = len(input_roots & output_roots)
        required_overlap = 1 if len(input_roots) <= 2 else 2

        return similarity >= 0.16 or overlap >= required_overlap

    def _text_similarity(self, left: str, right: str) -> float:
        left_tokens = {token for token in re.findall(r"\w+", left.lower()) if len(token) > 2}
        right_tokens = {token for token in re.findall(r"\w+", right.lower()) if len(token) > 2}
        if not left_tokens or not right_tokens:
            return 0.0

        union = left_tokens | right_tokens
        if not union:
            return 0.0

        return len(left_tokens & right_tokens) / len(union)

    def _token_roots(self, text: str) -> set:
        roots = set()
        for token in re.findall(r"\w+", text.lower()):
            if len(token) <= 2:
                continue
            roots.add(token[:3])
        return roots

    def _store_memory_candidates(self, candidates: List[str], thought: str):
        for candidate in candidates:
            normalized = candidate.lower()
            if any(memory["summary"].lower() == normalized for memory in self.sleep_memory_buffer):
                continue
            self.sleep_memory_buffer.append({
                "iteration": str(self.current_iteration),
                "summary": candidate,
                "source": thought[:220],
            })

        self.sleep_memory_buffer = self.sleep_memory_buffer[-LONG_TERM_MEMORY_LIMIT:]

    async def _handle_environment_action(self, parsed: Dict[str, object]) -> Optional[Dict[str, object]]:
        """Execute an ACT tick in the world. Returns the world result dict (or None)."""
        if parsed.get("action") != "ACT":
            return None

        action_target = str(parsed.get("action_target", "none") or "none")
        # Special-case: allow agents to emit a send_telegram_message action
        if action_target in ("send_telegram_message", "telegram_send", "telegram_message"):
            # Expect the command to be either a plain string or a JSON object with text/chat_id
            raw = parsed.get("action_command", "") or ""
            text = ""
            chat_id = None
            if isinstance(raw, dict):
                text = str(raw.get("text", ""))
                chat_id = raw.get("chat_id")
            else:
                # try parse JSON
                try:
                    parsed_cmd = json.loads(str(raw))
                    if isinstance(parsed_cmd, dict):
                        text = str(parsed_cmd.get("text", ""))
                        chat_id = parsed_cmd.get("chat_id")
                    else:
                        text = str(parsed_cmd)
                except Exception:
                    text = str(raw)

            # perform send via environment (run in executor to avoid blocking)
            try:
                loop = asyncio.get_event_loop()
                send_fn = lambda: self.environment_world.send_message(text, via_cli=True, chat_id=chat_id)
                ok = await loop.run_in_executor(None, send_fn)
            except Exception as exc:
                ok = False

            result = {
                "target": action_target,
                "status": "executed" if ok else "failed",
                "executed": bool(ok),
                "intent": f"send_telegram_message -> {text[:80]}",
                "result": f"sent={ok}",
                "summary": f"telegram send {'ok' if ok else 'failed'}",
            }

            self.action_events += 1
            self.last_world_result = str(result.get("summary", "No world result."))
            # Track async bridge delegation
            if result.get("status") == "sent" and action_target not in ("execute_wsl", "write_file"):
                self.bridge_pending = True
                self.bridge_sent_tick = self.current_iteration
                print(f"📤 Bridge: delegated '{action_target}' to OpenCode (tick {self.current_iteration})")
            self.sensory_buffer.append({
                "summary": self.last_world_result,
                "formatted": str(result.get("result", "")),
                "reason": str(parsed.get("reason", "telegram send requested")),
            })
            self.sensory_buffer = self.sensory_buffer[-4:]
            self._store_memory_candidates([self.last_world_result], str(result.get("result", "")))

            asyncio.create_task(self._record_event(
                self.current_iteration,
                "Дія",
                str(result.get("intent", "")),
                self._with_event_metadata(
                    {
                        "thought": str(result.get("intent", "")),
                        "thought_type": "intention",
                        "phase": "awake",
                        "action": "ACT",
                        "action_target": result.get("target", action_target),
                        "action_mode": self.environment_mode,
                        "action_command": str(parsed.get("action_command", "")),
                        "action_status": result.get("status", "proposed"),
                        "action_stage": "intent",
                        "reason": str(parsed.get("reason", "telegram send requested")),
                        "visibility": "internal",
                        "outward": "",
                    },
                    "action",
                    self.last_metrics,
                ),
            ))

            return result
        try:
            result = self.environment_world.handle_action(
                target=action_target,
                command=str(parsed.get("action_command", "")),
                timeout=int(parsed.get("action_timeout") or 0) or None,
                reason=str(parsed.get("reason", "the stream requested a concrete world read")),
                task=self.task,
                iteration=self.current_iteration,
                max_iterations=self.max_iterations,
                active_nodes=self.active_nodes,
                unresolved_items=self.unresolved_items,
                sleep_memory_buffer=self.sleep_memory_buffer,
                last_outward_message=self.last_outward_message,
                last_sleep_summary=self.last_sleep_summary,
                last_metrics=self.last_metrics,
                persistent_memory={
                    "recall": self.last_persistent_recall,
                    "sleep_summary": self.last_sleep_memory_summary,
                    "stats": self.memory_service.get_stats(),
                },
            )
        except Exception as exc:
            result = {
                "target": action_target,
                "status": "failed",
                "executed": False,
                "intent": f"Action target {action_target} failed during world execution.",
                "result": f"Mode={self.environment_mode}; status=failed. World action raised: {str(exc)}",
                "summary": f"world action failed: {action_target}",
            }

        self.action_events += 1
        self.last_world_result = str(result.get("summary", "No world result."))
        # Track async bridge delegation
        if result.get("status") == "sent" and action_target not in ("execute_wsl", "write_file"):
            self.bridge_pending = True
            self.bridge_sent_tick = self.current_iteration
            print(f"📤 Bridge: delegated '{action_target}' to OpenCode (tick {self.current_iteration})")
        self.sensory_buffer.append({
            "summary": self.last_world_result,
            "formatted": str(result.get("result", "")),
            "reason": str(parsed.get("reason", "environment affordance engaged")),
        })
        self.sensory_buffer = self.sensory_buffer[-4:]
        self._store_memory_candidates([self.last_world_result], str(result.get("result", "")))

        asyncio.create_task(self._record_event(
            self.current_iteration,
            "Дія",
            str(result.get("intent", "")),
            self._with_event_metadata(
                {
                    "thought": str(result.get("intent", "")),
                    "thought_type": "intention",
                    "phase": "awake",
                    "action": "ACT",
                    "action_target": result.get("target", action_target),
                    "action_mode": self.environment_mode,
                    "action_command": str(parsed.get("action_command", "")),
                    "action_status": result.get("status", "proposed"),
                    "action_stage": "intent",
                    "reason": str(parsed.get("reason", "environment affordance engaged")),
                    "visibility": "internal",
                    "outward": "",
                },
                "action",
                self.last_metrics,
            ),
        ))

        asyncio.create_task(self._record_event(
            self.current_iteration,
            "Світ",
            str(result.get("result", "")),
            self._with_event_metadata(
                {
                    "thought": str(result.get("result", "")),
                    "thought_type": "observation",
                    "phase": "awake",
                    "action": "CONTINUE",
                    "action_target": result.get("target", action_target),
                    "action_mode": self.environment_mode,
                    "action_command": str(parsed.get("action_command", "")),
                    "action_status": result.get("status", "proposed"),
                    "action_stage": "result",
                    "reason": str(parsed.get("reason", "environment affordance engaged")),
                    "visibility": "internal",
                    "outward": "",
                },
                "action",
                self.last_metrics,
            ),
        ))

        return result

    def _on_wsl_command_update(self, update: Dict[str, object]):
        """Callback from EnvironmentWorld when async WSL command updates are available."""
        text = (
            f"WSL Async Update: command={update.get('command')} status={update.get('status')}\n"
            f"stdout={update.get('stdout', '')}\n"
            f"stderr={update.get('stderr', '')}\n"
            f"progress={update.get('progress', [])}"
        )
        # Record as a non-blocking event
        asyncio.create_task(self._record_event(
            self.current_iteration,
            "WSL",
            text,
            self._with_event_metadata(
                {
                    "thought": f"WSL command update {update.get('command')}",
                    "thought_type": "observation",
                    "phase": "awake",
                    "action": "CONTINUE",
                    "action_target": "execute_wsl",
                    "action_command": update.get('command', ''),
                    "action_status": update.get('status', ''),
                    "reason": "asynchronous WSL command progress",
                    "visibility": "internal",
                    "outward": "",
                },
                "action",
                self.last_metrics,
            ),
        ))

    def _should_sense(self, parsed: Dict[str, object]) -> bool:
        return bool(parsed.get("sense_request") or parsed.get("action") == "SENSE")

    def _should_sleep(self, parsed: Dict[str, object]) -> bool:
        requested = parsed.get("action") == "SLEEP" or parsed.get("sleep") in {"light", "deep"}
        forced = self.last_metrics["context_load"] >= FORCED_SLEEP_CONTEXT_RATIO
        pressured = self.last_metrics["sleep_pressure"] >= SLEEP_TRIGGER_THRESHOLD
        critical = self.last_metrics["sleep_pressure"] >= CRITICAL_SLEEP_PRESSURE
        within_cooldown = (self.current_iteration - self.last_sleep_iteration) <= MIN_AWAKE_TICKS_BETWEEN_SLEEP

        if within_cooldown and not (forced or critical):
            return False

        return bool(requested or forced or pressured)

    def _capture_console_snapshot(self, reason: str) -> Dict[str, str]:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        summary = (
            f"Runtime snapshot at {timestamp}: active_nodes={len(self.active_nodes)}, "
            f"unresolved={len(self.unresolved_items)}, memory={len(self.sleep_memory_buffer)}"
        )
        formatted = (
            f"[CONSOLE_SNAPSHOT]\n"
            f"timestamp: {timestamp}\n"
            f"task: {self.task}\n"
            f"iteration: {self.current_iteration}/{self.max_iterations}\n"
            f"active_nodes: {len(self.active_nodes)}\n"
            f"unresolved: {len(self.unresolved_items)}\n"
            f"memory_items: {len(self.sleep_memory_buffer)}\n"
            f"reason: {reason}\n"
            f"[/CONSOLE_SNAPSHOT]"
        )
        return {
            "summary": summary,
            "formatted": formatted,
            "reason": reason,
        }

    # ── Metacognition: L1 appraisal ─────────────────────────────────────────

    async def _run_appraisal(self, parsed: Dict[str, object], world_result: Dict[str, object]):
        """L1 reflex: judge one executed action. Triggered by code, never by the model."""
        if not L1_APPRAISAL_ENABLED:
            return

        known = self.appraisal_ledger.known_directions()
        known_block = "\n".join(f"- {d}" for d in known) or "- none yet"
        result_text = str(world_result.get("result", ""))[:1200]
        exit_code = world_result.get("exit_code")
        stderr_text = str(world_result.get("stderr", "") or "")[:500]
        external_contact = world_result.get("external_contact") or {}
        if external_contact.get("attempted"):
            contact_line = (
                f"attempted, host={external_contact.get('host')}, "
                f"reached={external_contact.get('reached')}"
            )
        else:
            contact_line = "none (no external host targeted by this action)"
        context = (
            "[APPRAISE_ACTION]\n"
            f"TASK: {self.task}\n"
            f"COMMITMENT: {self.self_state.get('commitment', 'none')}\n"
            f"TICK: {self.current_iteration}\n"
            f"ACTION_TARGET: {world_result.get('target', 'none')}\n"
            f"ACTION_COMMAND: {str(parsed.get('action_command', ''))[:300]}\n"
            f"ACTION_STATUS: {world_result.get('status', 'unknown')}\n"
            f"INTENTION: {str(parsed.get('reason', ''))[:300]}\n"
            f"EXIT_CODE: {exit_code if exit_code is not None else 'n/a'}\n"
            f"RESULT:\n{result_text}\n"
            f"STDERR:\n{stderr_text or '(empty)'}\n"
            f"EXTERNAL_CONTACT: {contact_line}\n"
            f"KNOWN_DIRECTIONS:\n{known_block}\n"
            "[/APPRAISE_ACTION]"
        )

        try:
            raw = await asyncio.wait_for(
                self.appraisal_agent.process_input(context),
                timeout=L1_APPRAISAL_TIMEOUT_SEC,
            )
        except Exception as exc:
            self.logger.warning("L1 appraisal skipped on tick %s: %s", self.current_iteration, exc)
            return

        appraisal = parse_appraisal(raw)
        # Non-self-token gate: EVIDENCE must be a structured reference the code
        # resolves against facts it already computed — never the model's prose.
        facts = {
            "exit_code": exit_code, "output": result_text, "stderr": stderr_text,
            "external_contact": external_contact,
        }
        appraisal = ground_appraisal(appraisal, facts)

        # Feed the phase-completion judge's evidence window: any tick whose
        # own facts just cleared L1 grounding is eligible to be cited LATER
        # by a phase_complete: claim, even if that claim lands a few ticks
        # after the verification itself (see ground_phase_completion).
        if appraisal["verdict"] in ("advanced", "failed") and appraisal.get("evidence_tokens_resolved", 0) > 0:
            self.recent_verified_facts.append({
                "tick": self.current_iteration,
                "direction": appraisal.get("direction", ""),
                "facts": facts,
            })
            self.recent_verified_facts = self.recent_verified_facts[-PHASE_EVIDENCE_CACHE_SIZE:]

        # Phase-completion judge: does the PLAN converge, not just this tick.
        # Only ever fires on a tick whose own evidence already cleared L1 —
        # this is a stricter, ADDITIONAL check layered on top, not a shortcut.
        if appraisal["verdict"] == "advanced" and appraisal["direction"].startswith("phase_complete:"):
            phase_result = self._verify_phase_claim(appraisal["direction"], appraisal["evidence"], facts)
            appraisal["phase_verification"] = phase_result
            if phase_result["verified"]:
                self.phase_ledger.record(
                    phase_name=phase_result["phase_name"],
                    tick=self.current_iteration,
                    directions=phase_result["matched_directions"],
                    evidence_summary=appraisal["note"],
                )
                self.scratch.scribble(
                    tick=self.current_iteration,
                    thought=f"PHASE VERIFIED: {phase_result['phase_name']} "
                           f"({', '.join(phase_result['matched_directions'])})",
                    thought_type="integration",
                )
            else:
                appraisal["note"] = (
                    f"[PHASE CLAIM REJECTED: {'; '.join(phase_result['problems'])}] {appraisal['note']}"
                ).strip()

        self.appraisal_ledger.record(
            tick=self.current_iteration,
            direction=appraisal["direction"],
            verdict=appraisal["verdict"],
            note=appraisal["note"],
        )
        if appraisal["verdict"] == "advanced":
            self.last_success_iteration = self.current_iteration
            self.stalled_need_ticks = max(0, self.stalled_need_ticks - 1)

        self.last_appraisal = (
            f"verdict={appraisal['verdict']} | direction={appraisal['direction']} | "
            f"{appraisal['note']}"
            + (f" | next: {appraisal['directive']}" if appraisal["directive"] else "")
        )
        self.scratch.scribble(
            tick=self.current_iteration,
            thought=self.last_appraisal,
            thought_type="appraisal",
        )
        await self._record_event(
            self.current_iteration,
            "Оцінка",
            self.last_appraisal,
            self._with_event_metadata(
                {
                    "thought": self.last_appraisal,
                    "thought_type": "appraisal",
                    "phase": "awake",
                    "action": "CONTINUE",
                    "reason": "L1 appraisal reflex (scheduled by code)",
                    "visibility": "internal",
                    "outward": "",
                    "appraisal": appraisal,
                },
                "appraisal",
                self.last_metrics,
            ),
        )

    def _verify_phase_claim(self, direction: str, evidence: str, facts: Dict[str, object]) -> Dict[str, object]:
        """Parse 'phase_complete:<name>:<dir1>|<dir2>|...' and hand it to the
        deterministic checker. All the actual verification logic lives in
        ground_phase_completion — this just extracts the claim and supplies
        the ledger aggregate it needs to check against, plus the recent-facts
        window so the claim isn't limited to this exact tick's own evidence."""
        _, _, rest = direction.partition(":")
        phase_name, _, dirs_raw = rest.partition(":")
        claimed_directions = [d.strip() for d in dirs_raw.split("|") if d.strip()]
        aggregate = self.appraisal_ledger.aggregate()
        return ground_phase_completion(
            phase_name.strip(), claimed_directions, evidence, aggregate, facts,
            fact_history=self.recent_verified_facts,
        )

    # ── Metacognition: L3 strategic review ─────────────────────────────────

    def _should_run_strategic_review(self) -> bool:
        gap = self.current_iteration - self.last_l3_iteration
        if gap >= L3_REVIEW_INTERVAL:
            return True
        # Early review when survivability escalates — but never more often than MIN_GAP
        if self.survivability_state.get("status") == "critical" and gap >= L3_REVIEW_MIN_GAP:
            return True
        return False

    async def _maybe_run_strategic_review(self):
        if not self._should_run_strategic_review():
            return

        window_start = self.last_l3_iteration
        ledger_block = self.appraisal_ledger.summary_block(since_tick=window_start)
        active_nodes = "\n".join(f"- {item}" for item in self.active_nodes) or "- none"
        unresolved = "\n".join(f"- {item}" for item in self.unresolved_items) or "- none"
        strategic_recall = self.memory_service.recall_for_tick(
            f"{self.task} | strategy pivot decisions failed approaches validated results",
            self.active_nodes,
            self.unresolved_items,
            self.self_state,
            [],
            top_k=6,
        )

        context = (
            "[STRATEGIC_REVIEW_REQUEST]\n"
            f"TASK: {self.task}\n"
            f"WINDOW: ticks {window_start}–{self.current_iteration} "
            f"({self.current_iteration - window_start} ticks, review #{self.l3_review_count + 1})\n"
            f"SURVIVABILITY: {self.survivability_state.get('status', 'stable')} "
            f"(stalled_ticks={self.survivability_state.get('stalled_ticks', 0)}, "
            f"last_success_tick={self.last_success_iteration})\n"
            f"PREVIOUS_DIRECTIVE: {self.strategic_directive or 'none'}\n\n"
            f"[DIRECTION_AGGREGATES]\n{ledger_block}\n[/DIRECTION_AGGREGATES]\n\n"
            f"[ACTIVE_NODES]\n{active_nodes}\n[/ACTIVE_NODES]\n\n"
            f"[UNRESOLVED]\n{unresolved}\n[/UNRESOLVED]\n\n"
            f"[LAST_OUTWARD]\n{self.last_outward_message or 'none'}\n[/LAST_OUTWARD]\n\n"
            f"[VERIFIED_PHASES]\n{self.phase_ledger.summary_block()}\n[/VERIFIED_PHASES]\n\n"
            f"[PERSISTENT_RECALL]\n{strategic_recall['text']}\n[/PERSISTENT_RECALL]\n"
            "[/STRATEGIC_REVIEW_REQUEST]"
        )

        try:
            raw = await asyncio.wait_for(
                self.strategic_reviewer.process_input(context),
                timeout=L3_REVIEW_TIMEOUT_SEC,
            )
        except Exception as exc:
            self.logger.warning("L3 review skipped on tick %s: %s", self.current_iteration, exc)
            # Do not retry every tick after a failure — wait at least MIN_GAP
            self.last_l3_iteration = self.current_iteration - L3_REVIEW_INTERVAL + L3_REVIEW_MIN_GAP
            return

        review = parse_strategic_review(raw)
        # Non-self-token gate: cross-check kill_list/next_bets against the
        # exact ledger aggregate and the memory graph's disputed/superseded
        # facts — code-verified, not trusted on L3's word alone.
        aggregate = self.appraisal_ledger.aggregate(since_tick=window_start)
        disputed_facts = [
            {"content": node.content, "status": node.status}
            for node in self.memory_graph.nodes.values()
            if node.status != "active"
        ]
        review = ground_strategic_review(review, aggregate, disputed_facts)
        self.last_l3_iteration = self.current_iteration
        self.l3_review_count += 1

        directive_parts = [review["directive"] or "continue current course"]
        if review["kill_list"]:
            directive_parts.append("STOP: " + "; ".join(review["kill_list"][:3]))
        if review["next_bets"]:
            directive_parts.append("BETS: " + "; ".join(review["next_bets"][:3]))
        self.strategic_directive = (
            f"[review #{self.l3_review_count} @ tick {self.current_iteration}, "
            f"verdict={review['verdict']}] " + " | ".join(directive_parts)
        )[:600]

        summary = (
            f"L3 review #{self.l3_review_count}: verdict={review['verdict']} "
            f"confidence={review['confidence']}. {review['diagnosis']}"
        )
        if review.get("grounding_flags"):
            summary += " | grounding flags: " + "; ".join(review["grounding_flags"][:3])
        self.scratch.scribble(
            tick=self.current_iteration,
            thought=summary[:300],
            thought_type="analysis",
        )
        # Feed the decision into sleep consolidation as a first-class memory candidate
        self._store_memory_candidates(
            [f"Strategic review #{self.l3_review_count} (tick {self.current_iteration}): "
             f"{review['verdict']} — {self.strategic_directive}"],
            summary,
        )
        await self._record_event(
            self.current_iteration,
            "Стратег",
            raw,
            self._with_event_metadata(
                {
                    "thought": summary,
                    "thought_type": "analysis",
                    "phase": "awake",
                    "action": "CONTINUE",
                    "reason": "L3 strategic review (scheduled by code)",
                    "visibility": "internal",
                    "outward": "",
                    "review": {key: review[key] for key in
                               ("verdict", "confidence", "diagnosis", "kill_list", "next_bets", "directive")},
                    "grounding_flags": review.get("grounding_flags", []),
                },
                "review",
                self.last_metrics,
            ),
        )

    async def _run_sleep_cycle(self, trigger: Dict[str, object]) -> bool:
        """Sleep consolidation. Returns False if the cycle was aborted.

        A failed reflection must NOT destroy state: previously any API error here
        propagated up and killed the whole autonomous session, or (worse) a hang
        blocked the loop forever because this call had no timeout.
        On failure we keep scratch, keep the agent history, and stay awake.
        """
        sleep_context = self._build_sleep_reflection_context(trigger)
        try:
            raw_reflection = await asyncio.wait_for(
                self.sleep_reflector.process_input(sleep_context),
                timeout=SLEEP_REFLECTION_TIMEOUT_SEC,
            )
        except Exception as exc:
            note = f"Sleep reflection failed on tick {self.current_iteration}: {exc}. Staying awake, nothing discarded."
            self.logger.warning(note)
            await self._record_event(
                self.current_iteration,
                "Сон",
                note,
                self._with_event_metadata(
                    {"thought": note, "thought_type": "error", "phase": "awake",
                     "action": "CONTINUE", "visibility": "internal", "outward": ""},
                    "system",
                    self.last_metrics,
                ),
            )
            # Push the next natural sleep attempt out of the cooldown window
            self.last_sleep_iteration = self.current_iteration
            return False
        reflection = parse_sleep_reflection(raw_reflection)

        # perform intentional alignment ritual during the sleep cycle
        tensions = self.compute_tensions({})
        try:
            ritual_result = await asyncio.wait_for(
                self.sleep_reflector.perform_intentional_alignment(tensions, self.self_state, self.needs_state, self.task),
                timeout=20.0,
            )
            reflection["ritual"] = ritual_result
        except asyncio.TimeoutError:
            reflection["ritual"] = {"confession": "ritual timeout", "intent": {}, "raw": ""}
            await self._record_event(
                self.current_iteration,
                "Система",
                f"Ritual timeout at iteration {self.current_iteration}",
                self._with_event_metadata(
                    {"thought": "ritual timeout", "thought_type": "error", "phase": "sleep", "action": "CONTINUE", "visibility": "internal"},
                    "system",
                    self.last_metrics,
                ),
            )
        except Exception as exc:
            reflection["ritual"] = {"confession": f"ritual failed: {str(exc)}", "intent": {}, "raw": ""}
            await self._record_event(
                self.current_iteration,
                "Система",
                f"Ritual error at iteration {self.current_iteration}: {str(exc)}",
                self._with_event_metadata(
                    {"thought": str(exc), "thought_type": "error", "phase": "sleep", "action": "CONTINUE", "visibility": "internal"},
                    "system",
                    self.last_metrics,
                ),
            )
        snapshot = self._build_sleep_snapshot(trigger, reflection)
        aura_summary = self.memory_service.apply_sleep_reflection(
            iteration=self.current_iteration,
            reflection=reflection,
            task=self.task,
            needs_state=self.needs_state,
            self_state=self.self_state,
        )
        self.last_sleep_memory_summary = str(aura_summary.get("summary", "Aura sleep consolidation complete."))
        # ── Distill proven recipes into procedural memory ──
        new_skills = 0
        for skill in reflection.get("store_skills", []):
            try:
                if self.skills.add(
                    name=skill["name"],
                    when=skill.get("when", ""),
                    recipe=skill["recipe"],
                    born_tick=self.current_iteration,
                ):
                    new_skills += 1
            except Exception:
                pass
        if new_skills:
            self.last_sleep_memory_summary += (
                f" | skills: +{new_skills} new, {self.skills.count()} total"
            )
        # ── Associative graph: episode + stored knowledge + reconsolidation ──
        try:
            cycle_summary = str(reflection.get("cycle_summary", "")).strip()
            episode_id = ""
            if cycle_summary:
                episode_id = self.memory_graph.add(
                    cycle_summary, kind="episode", born_tick=self.current_iteration,
                )
            for key, kind in [("store_decisions", "decision"),
                              ("store_domain", "fact"),
                              ("store_identity", "principle")]:
                for item in reflection.get(key, [])[:8]:
                    node_id = self.memory_graph.add(
                        str(item), kind=kind, born_tick=self.current_iteration,
                    )
                    if node_id and episode_id:
                        self.memory_graph.link(node_id, episode_id, "born_in")
            belief_logs = []
            for update in reflection.get("belief_updates", [])[:6]:
                log_line = self.memory_graph.apply_belief_update(
                    claim=update["claim"], status=update["status"],
                    evidence=update.get("evidence", ""), tick=self.current_iteration,
                )
                belief_logs.append(log_line)
                self.scratch.scribble(
                    tick=self.current_iteration, thought=log_line,
                    thought_type="memory",
                )
            self.memory_graph.decay_all()
            graph_stats = self.memory_graph.stats()
            self.last_sleep_memory_summary += (
                f" | graph: {graph_stats['nodes']}n/{graph_stats['edges']}e"
                f" (disputed={graph_stats['disputed']}, superseded={graph_stats['superseded']})"
                + (f"; reconsolidated: {len(belief_logs)}" if belief_logs else "")
            )
        except Exception as exc:
            self.logger.warning("memory graph consolidation failed: %s", exc)
        # ── Clear short-term scratch after curation ──
        self.scratch.clear()
        snapshot["consolidation"] = (
            snapshot["consolidation"].replace("[/SLEEP_MEMORY]", f"\n{self.last_sleep_memory_summary}\n[/SLEEP_MEMORY]")
        )
        self.sleep_archive.append({
            "snapshot": snapshot,
            "reflection": reflection,
            "raw": raw_reflection,
        })
        self.last_sleep_summary = snapshot["summary"]

        for stage_key, stage_title in [
            ("analysis", "Аналіз сну"),
            ("compression", "Стиснення"),
            ("consolidation", "Пам'ять"),
            ("awakening", "Пробудження"),
        ]:
            await self._record_event(
                self.current_iteration,
                "Сон",
                snapshot[stage_key],
                self._with_event_metadata(
                    {
                        "thought": snapshot[stage_key],
                        "thought_type": "sleep-signal",
                        "phase": "awake" if stage_key == "awakening" else "sleep",
                        "action": "CONTINUE",
                        "reason": snapshot["reason"],
                        "sleep_stage": stage_key,
                        "visibility": "external" if stage_key == "awakening" else "internal",
                        "outward": snapshot["summary"] if stage_key == "awakening" else "",
                    },
                    "sleep",
                    self.last_metrics,
                ),
            )

        self.cognitive_agent.reset()
        self.sleep_reflector.reset()
        self.recent_thoughts = [snapshot["summary"]]
        self.recent_thought_types = ["sleep-signal"]
        self.recent_token_sets = []
        self.active_nodes = snapshot["carryover_nodes"]
        self.unresolved_items = snapshot["carryover_unresolved"]
        self._apply_sleep_self_model_updates(reflection.get("self_model_updates", {}), snapshot)
        self.sleep_memory_buffer.clear()
        return True

    def _build_sleep_reflection_context(self, trigger: Dict[str, object]) -> str:
        recent_events = self._collect_recent_sleep_events(limit=24)
        # Full scratch dump — EVERY thought since last sleep
        scratch_dump = self.scratch.dump_all(limit=100)
        scratch_block = "\n".join(f"- {item}" for item in scratch_dump) or "- scratch empty"
        
        persistent_recall = self.memory_service.recall_for_sleep(
            task=self.task,
            recent_events=recent_events,
            self_state=self.self_state,
            needs_state=self.needs_state,
        )

        recent_events_block = "\n".join(f"- {item}" for item in recent_events) or "- no recent events"
        # Show the reflector the FULL buffer — everything unseen here is silently
        # lost at clear(), which was dropping candidates beyond the last 10.
        sleep_buffer_block = "\n".join(
            f"- {item['summary']}" for item in self.sleep_memory_buffer[-LONG_TERM_MEMORY_LIMIT:]
        ) or "- sleep buffer empty"
        active_nodes = "\n".join(f"- {item}" for item in self.active_nodes) or "- none"
        unresolved = "\n".join(f"- {item}" for item in self.unresolved_items) or "- none"
        self_state_block = self._format_self_state_block(self.self_state)
        needs_block = self._format_needs_block(self.needs_state)
        survivability_block = self._format_survivability_block(self.survivability_state)

        return f"""[SLEEP_CONTEXT]
TASK: {self.task}
TICK: {self.current_iteration}/{self.max_iterations}
TRIGGER: {trigger.get('reason', 'Sleep requested.')}

[RECENT_EVENTS]
{recent_events_block}
[/RECENT_EVENTS]

[SCRATCH_DUMP]
{scratch_block}
[/SCRATCH_DUMP]

[SLEEP_BUFFER]
{sleep_buffer_block}
[/SLEEP_BUFFER]

[ACTIVE_NODES]
{active_nodes}
[/ACTIVE_NODES]

[UNRESOLVED]
{unresolved}
[/UNRESOLVED]

[SELF_STATE]
{self_state_block}
[/SELF_STATE]

[NEEDS]
{needs_block}
[/NEEDS]

[SURVIVABILITY]
{survivability_block}
[/SURVIVABILITY]

[PERSISTENT_RECALL]
QUERY: {persistent_recall['query'] or 'none'}
{persistent_recall['text']}
[/PERSISTENT_RECALL]

Interpret this cycle, preserve what matters, discard noise, and prepare the next awakening.
[/SLEEP_CONTEXT]"""

    def _collect_recent_sleep_events(self, limit: int = 24) -> List[str]:
        events = []
        for entry in self.iteration_history[-limit:]:
            parsed = entry.get("parsed", {})
            event_kind = parsed.get("event_kind", "thought")
            thought_type = parsed.get("thought_type") or parsed.get("sleep_stage") or "tick"
            text = str(parsed.get("thought") or entry.get("raw_output", "")).strip()
            if not text:
                continue
            compact = text.replace("\n", " ")[:220]
            events.append(f"tick={entry['iteration']} kind={event_kind} type={thought_type} :: {compact}")
        return events

    def _build_sleep_snapshot(self, trigger: Dict[str, object], reflection: Dict[str, object]) -> Dict[str, object]:
        patterns = reflection.get("dominant_patterns", [])
        next_active_nodes = reflection.get("next_active_nodes", []) or self.active_nodes[:3]
        carry_over = reflection.get("carry_over", []) or self.unresolved_items[:3]
        cycle_summary = reflection.get("cycle_summary") or "Sleep completed without a structured summary."
        awakening = reflection.get("awakening") or "Wake with a lighter working set and continue from the preserved tensions."
        discarded = reflection.get("discard", [])

        focus = "; ".join(next_active_nodes[:3]) or "No stable focus nodes identified."
        unresolved = "; ".join(carry_over[:3]) or "No unresolved tension remains."
        summary = (
            f"Прокидання після консолідації: focus={focus}; unresolved={unresolved}; "
            f"pressure={self.last_metrics['sleep_pressure']:.2f}"
        )

        return {
            "reason": str(trigger.get("reason", "Sleep pressure crossed threshold.")),
            "summary": summary,
            "analysis": (
                "[SLEEP_ANALYSIS]\n"
                f"Причина: {trigger.get('reason', 'Sleep pressure crossed threshold.')}\n"
                f"Підсумок циклу: {cycle_summary}\n"
                f"Домінантні патерни: {', '.join(patterns) if patterns else 'none'}\n"
                f"Відкинуто як шум: {', '.join(discarded) if discarded else 'nothing explicit'}\n"
                "[/SLEEP_ANALYSIS]"
            ),
            "compression": (
                "[SLEEP_COMPRESSION]\n"
                f"Наступні активні вузли: {focus}\n"
                f"Carry-over: {unresolved}\n"
                "[/SLEEP_COMPRESSION]"
            ),
            "consolidation": (
                "[SLEEP_MEMORY]\n"
                f"До запису були кандидати: {', '.join(memory['summary'] for memory in self.sleep_memory_buffer[-4:]) or 'none'}\n"
                f"Збереження по рішеннях сну: identity={', '.join(reflection.get('store_identity', [])) or 'none'}; domain={', '.join(reflection.get('store_domain', [])) or 'none'}; decisions={', '.join(reflection.get('store_decisions', [])) or 'none'}; working={', '.join(reflection.get('store_working', [])) or 'none'}\n"
                "[/SLEEP_MEMORY]"
            ),
            "awakening": (
                "[AWAKENING]\n"
                f"{awakening}\n"
                f"{summary}\n"
                "[/AWAKENING]"
            ),
            "carryover_nodes": next_active_nodes[:3],
            "carryover_unresolved": carry_over[:3],
        }

    def _apply_sleep_self_model_updates(self, updates: Dict[str, object], snapshot: Dict[str, object]):
        if not isinstance(updates, dict):
            return

        merged = dict(self.self_state)
        for key in ["identity", "current_mode", "dominant_need", "commitment", "recent_failure_pattern"]:
            value = str(updates.get(key, "")).strip() if updates.get(key) is not None else ""
            if not value or value.lower() in {"none", "keep existing"}:
                continue
            merged[key] = value

        merged["current_mode"] = "reflection"
        merged["commitment"] = str(merged.get("commitment") or snapshot.get("carryover_unresolved", ["wake and continue"])[0])
        self.self_state = merged

    def _with_event_metadata(self, parsed: Dict[str, object], event_kind: str, metrics: Dict[str, float]) -> Dict[str, object]:
        enriched = dict(parsed)
        enriched["event_kind"] = event_kind
        enriched["metrics"] = metrics
        enriched["active_node_count"] = len(self.active_nodes)
        enriched["unresolved_count"] = len(self.unresolved_items)
        enriched["memory_count"] = len(self.sleep_memory_buffer)
        enriched["self_state"] = dict(self.self_state)
        enriched["needs"] = dict(self.needs_state)
        enriched["survivability"] = dict(self.survivability_state)
        enriched["persistent_memory"] = {
            "recall": self.last_persistent_recall,
            "sleep_summary": self.last_sleep_memory_summary,
            "stats": self.memory_service.get_stats(),
        }
        enriched["scratch_count"] = self.scratch.count()
        enriched["completion_signal"] = parsed.get("action") == "COMPLETE"
        return enriched

    def _persist_state(self):
        now = time.time()
        latest = self.iteration_history[-1] if self.iteration_history else None
        # If we're persisting too quickly, append only the latest event to an append-only log and skip full rewrite
        try:
            if now - self._last_persist_time < self._persist_debounce_sec:
                if latest:
                    try:
                        self._history_log.parent.mkdir(parents=True, exist_ok=True)
                        with open(self._history_log, "a", encoding="utf-8") as f:
                            f.write(json.dumps({
                                "iteration": latest["iteration"],
                                "agent": latest["agent"],
                                "parsed": latest["parsed"],
                                "raw_output": latest.get("raw_output", ""),
                            }, ensure_ascii=False) + "\n")
                    except Exception:
                        pass
                return
        except Exception:
            # Fall back to full write if time checks fail
            pass

        snapshot = {
            "task": self.task,
            "prompt_mode": self.prompt_mode,
            "iteration": self.current_iteration,
            "max_iterations": self.max_iterations,
            "running": self.is_running,
            "paused": self.is_paused,
            "last_stop_reason": self.last_stop_reason,
            "last_completion_signal": self.last_completion_signal,
            "completion_signals": self.completion_signals,
            "last_sleep_iteration": self.last_sleep_iteration,
            "consecutive_sleep_cycles": self.consecutive_sleep_cycles,
            "pending_external_inputs": self.pending_external_inputs,
            "active_nodes": self.active_nodes,
            "unresolved": self.unresolved_items,
            "self_state": self.self_state,
            "needs": self.needs_state,
            "survivability": self.survivability_state,
            "metrics": self.last_metrics,
            "persistent_memory": {
                "recall": self.last_persistent_recall,
                "sleep_summary": self.last_sleep_memory_summary,
                "stats": self.memory_service.get_stats(),
            },
            "metacognition": {
                "ledger": self.appraisal_ledger.to_list(),
                "directive": self.strategic_directive,
                "last_l3_iteration": self.last_l3_iteration,
                "review_count": self.l3_review_count,
                "phases": self.phase_ledger.to_list(),
            },
            # Cap the snapshot: writing the full history here every 2s was how
            # session_state.json grew to 32 MB. Full history → session_history.log.
            "history": self.iteration_history[-PERSIST_HISTORY_LIMIT:],
            "stats": self.get_dashboard_stats(),
        }

        try:
            SESSION_STATE_FILE.write_text(
                json.dumps(snapshot, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception:
            pass

        # Append latest event to history log for fast incremental writes
        if latest:
            try:
                self._history_log.parent.mkdir(parents=True, exist_ok=True)
                with open(self._history_log, "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "iteration": latest["iteration"],
                        "agent": latest["agent"],
                        "parsed": latest["parsed"],
                        "raw_output": latest.get("raw_output", ""),
                    }, ensure_ascii=False) + "\n")
            except Exception:
                pass

        self._last_persist_time = now

    
