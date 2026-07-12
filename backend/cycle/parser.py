"""
Парсер для виділення структурованих блоків з відповідей агентів
"""
import re
from typing import Dict, List


def _extract_block(text: str, block_names: List[str]) -> str:
    for name in block_names:
        match = re.search(rf'\[{name}\](.*?)\[/{name}\]', text, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return ""


def _extract_list_block(text: str, block_names: List[str]) -> List[str]:
    block = _extract_block(text, block_names)
    if not block or block.lower() == "none":
        return []

    items = []
    for line in block.splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        cleaned = re.sub(r'^[\-•*]\s*', '', cleaned)
        if cleaned:
            items.append(cleaned)

    return items


def _parse_key_value_lines(block: str) -> Dict[str, str]:
    result = {}
    for line in block.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        result[key.strip().lower()] = value.strip()
    return result


def _parse_action_block(block: str) -> Dict[str, str]:
    """Parse the ACTION block where COMMAND may span MULTIPLE lines.

    The generic key:value parser read line-by-line, so any multi-line COMMAND
    (a script, a heredoc) silently lost everything after its first line — the
    root cause of every '28 bytes written' / 'heredoc EOF' battle across four
    sessions. Here COMMAND accumulates until the next KNOWN key line.
    """
    known_keys = {"action", "target", "mode", "command", "cmd", "timeout", "reason"}
    result: Dict[str, str] = {}
    current_key = None
    for line in block.splitlines():
        match = re.match(r"^\s*([A-Za-z_]+)\s*:\s*(.*)$", line)
        key = match.group(1).lower() if match else None
        if key in known_keys:
            current_key = key
            value = match.group(2)
            result[current_key] = (result[current_key] + "\n" + value) if current_key in result else value
        elif current_key in {"command", "cmd"}:
            # continuation line of a multi-line command (script body etc.)
            result[current_key] += "\n" + line
        # continuation of other keys is ignored — they are single-line by contract
    return {k: v.strip() for k, v in result.items()}


def _parse_timeout(value: str) -> int:
    """Extract agent-requested TIMEOUT seconds; 0 means 'use default'."""
    digits = re.sub(r"\D", "", str(value))
    return int(digits) if digits else 0


def parse_cognitive_output(text: str) -> Dict[str, object]:
    """Parse the structured output of the single cognitive agent."""
    state_block = _extract_block(text, ["STATE"])
    self_state_block = _extract_block(text, ["SELF_STATE"])
    needs_block = _extract_block(text, ["NEEDS"])
    action_block = _extract_block(text, ["ACTION"])
    state = _parse_key_value_lines(state_block) if state_block else {}
    self_state = _parse_key_value_lines(self_state_block) if self_state_block else {}
    needs = _parse_key_value_lines(needs_block) if needs_block else {}
    action = _parse_action_block(action_block) if action_block else {}

    thought = _extract_block(text, ["THOUGHT"])
    outward = _extract_block(text, ["OUTWARD"])
    if outward.lower() == "none":
        outward = ""

    result = {
        "phase": state.get("phase", "awake"),
        "thought_type": state.get("thought_type", "observation"),
        "visibility": state.get("visibility", "internal"),
        "sense_request": state.get("sense_request", "no").lower() == "yes",
        "memory_query": state.get("memory_query", "no").lower() == "yes",
        "sleep": state.get("sleep", "none"),
        "thought": thought or text.strip(),
        "outward": outward,
        "self_state": {
            "identity": self_state.get("identity", "continuous cognitive stream"),
            "current_mode": self_state.get("current_mode", "exploration"),
            "dominant_need": self_state.get("dominant_need", "orientation"),
            "tension": self_state.get("tension", "0.50"),
            "commitment": self_state.get("commitment", "stabilize the next step"),
            "recent_failure_pattern": self_state.get("recent_failure_pattern", "none"),
        },
        "needs": {
            "coherence": needs.get("coherence", "0.00"),
            "novelty": needs.get("novelty", "0.00"),
            "agency": needs.get("agency", "0.00"),
            "continuity": needs.get("continuity", "0.00"),
            "orientation": needs.get("orientation", "0.00"),
            "relation": needs.get("relation", "0.00"),
            "integration": needs.get("integration", "0.00"),
        },
        "active_nodes": _extract_list_block(text, ["ACTIVE_NODES"]),
        "unresolved": _extract_list_block(text, ["UNRESOLVED"]),
        "memory_candidates": _extract_list_block(text, ["MEMORY_CANDIDATES"]),
        "action": action.get("action", "CONTINUE").upper(),
        "action_target": action.get("target", action.get("action_target", "none")).strip().lower(),
        "action_mode": action.get("mode", action.get("action_mode", "observe")).strip().lower(),
        "action_command": action.get("command", action.get("cmd", "")).strip(),
        "action_timeout": _parse_timeout(action.get("timeout", "")),
        "reason": action.get("reason", "Continue the cognitive stream."),
    }

    return result


def _parse_skill_lines(items: List[str]) -> List[Dict[str, str]]:
    """Parse STORE_SKILLS lines of the form 'NAME: x | WHEN: y | RECIPE: z'."""
    skills = []
    for item in items:
        if item.strip().lower() in {"none", "(none)"}:
            continue
        parts: Dict[str, str] = {}
        for chunk in item.split("|"):
            if ":" not in chunk:
                continue
            key, value = chunk.split(":", 1)
            parts[key.strip().lower()] = value.strip()
        if parts.get("name") and parts.get("recipe"):
            skills.append({
                "name": parts["name"],
                "when": parts.get("when", ""),
                "recipe": parts["recipe"],
            })
    return skills


def _parse_belief_lines(items: List[str]) -> List[Dict[str, str]]:
    """Parse BELIEF_UPDATES lines: 'CLAIM: x | STATUS: confirmed | EVIDENCE: y'."""
    updates = []
    for item in items:
        if item.strip().lower() in {"none", "(none)"}:
            continue
        parts: Dict[str, str] = {}
        for chunk in item.split("|"):
            if ":" not in chunk:
                continue
            key, value = chunk.split(":", 1)
            parts[key.strip().lower()] = value.strip()
        status = parts.get("status", "").lower()
        if parts.get("claim") and status in {"confirmed", "contradicted"}:
            updates.append({
                "claim": parts["claim"],
                "status": status,
                "evidence": parts.get("evidence", ""),
            })
    return updates


def parse_sleep_reflection(text: str) -> Dict[str, object]:
    """Parse the structured output of the reflective sleep phase."""
    updates_block = _extract_block(text, ["SELF_MODEL_UPDATES"])
    updates = _parse_key_value_lines(updates_block) if updates_block else {}

    return {
        "cycle_summary": _extract_block(text, ["CYCLE_SUMMARY"]),
        "dominant_patterns": _extract_list_block(text, ["DOMINANT_PATTERNS"]),
        "next_active_nodes": _extract_list_block(text, ["NEXT_ACTIVE_NODES"]),
        "store_identity": _extract_list_block(text, ["STORE_IDENTITY"]),
        "store_domain": _extract_list_block(text, ["STORE_DOMAIN"]),
        "store_decisions": _extract_list_block(text, ["STORE_DECISIONS"]),
        "store_working": _extract_list_block(text, ["STORE_WORKING"]),
        "store_skills": _parse_skill_lines(_extract_list_block(text, ["STORE_SKILLS"])),
        "belief_updates": _parse_belief_lines(_extract_list_block(text, ["BELIEF_UPDATES"])),
        "discard": _extract_list_block(text, ["DISCARD"]),
        "self_model_updates": {
            "identity": updates.get("identity", ""),
            "current_mode": updates.get("current_mode", ""),
            "dominant_need": updates.get("dominant_need", ""),
            "commitment": updates.get("commitment", ""),
            "recent_failure_pattern": updates.get("recent_failure_pattern", ""),
        },
        "carry_over": _extract_list_block(text, ["CARRY_OVER"]),
        "awakening": _extract_block(text, ["AWAKENING"]),
        "raw": text.strip(),
    }


def parse_appraisal(text: str) -> Dict[str, str]:
    """Parse the L1 appraisal reflex output."""
    block = _extract_block(text, ["APPRAISAL"])
    fields = _parse_key_value_lines(block) if block else {}
    verdict = fields.get("verdict", "neutral").strip().lower()
    if verdict not in {"advanced", "neutral", "failed"}:
        verdict = "neutral"
    directive = fields.get("directive", "").strip()
    if directive.lower() == "none":
        directive = ""
    evidence = fields.get("evidence", "").strip()
    if evidence.lower() in {"none", "(none)"}:
        evidence = ""
    return {
        "verdict": verdict,
        "direction": fields.get("direction", "unlabeled").strip(),
        "evidence": evidence,
        "note": fields.get("note", "").strip(),
        "directive": directive,
        "raw": text.strip(),
    }


def parse_strategic_review(text: str) -> Dict[str, object]:
    """Parse the L3 strategic review output."""
    review_block = _extract_block(text, ["REVIEW"])
    review = _parse_key_value_lines(review_block) if review_block else {}
    verdict = review.get("verdict", "continue").strip().lower()
    if verdict not in {"continue", "adjust", "pivot", "explore"}:
        verdict = "continue"
    kill_list = [
        item for item in _extract_list_block(text, ["KILL_LIST"])
        if item.strip().lower() != "none"
    ]
    return {
        "verdict": verdict,
        "confidence": review.get("confidence", "0.5"),
        "diagnosis": _extract_block(text, ["DIAGNOSIS"]),
        "kill_list": kill_list,
        "next_bets": _extract_list_block(text, ["NEXT_BETS"]),
        "directive": _extract_block(text, ["DIRECTIVE"]),
        "raw": text.strip(),
    }


def parse_ritual_output(text: str) -> Dict[str, object]:
    """Parse ritual / intentional alignment outputs containing CONFESSION and INTENT blocks."""
    confession = _extract_block(text, ["CONFESSION"]) or _extract_block(text, ["SPOVID", "SPOVIDANIE"]) or ""
    intent_block = _extract_block(text, ["INTENT"]) or _extract_block(text, ["NAMIR"]) or ""
    alignment = _extract_block(text, ["ALIGNMENT", "HIGHER_REFERENCE"]) or ""

    intent_kv = _parse_key_value_lines(intent_block) if intent_block else {}

    return {
        "confession": confession.strip(),
        "intent_text": intent_block.strip(),
        "intent": {
            "action": intent_kv.get("action", ""),
            "target": intent_kv.get("target", ""),
            "alignment_target": intent_kv.get("alignment_target", ""),
            "confidence": intent_kv.get("confidence", "0.0"),
        },
        "alignment": alignment.strip(),
        "raw": text.strip(),
    }


def parse_thinker_output(text: str) -> Dict[str, str]:
    """
    Парсити відповідь Мислителя
    
    Returns:
        {
            "thought_number": "N",
            "thought": "текст думки",
            "question": "текст питання"
        }
    """
    result = {}
    
    # Витягнути [ДУМКА_N]...[/ДУМКА] або [THOUGHT_N]...[/THOUGHT]
    thought_match = re.search(r'\[(ДУМКА|THOUGHT)_(\d+)\](.*?)\[/\1\]', text, re.DOTALL)
    if thought_match:
        result["thought_number"] = thought_match.group(2)
        result["thought"] = thought_match.group(3).strip()
    
    # Витягнути [ПИТАННЯ]...[/ПИТАННЯ] або [QUESTION]...[/QUESTION]
    question_match = re.search(r'\[(ПИТАННЯ|QUESTION)\](.*?)\[/\1\]', text, re.DOTALL)
    if question_match:
        result["question"] = question_match.group(2).strip()
    
    return result


def parse_context_manager_output(text: str) -> Dict[str, str]:
    """
    Парсити відповідь Контекст-менеджера
    
    Returns:
        {
            "data_for_thinker": "текст з даними",
            "system_command": "текст команди" (опціонально)
        }
    """
    result = {}
    
    # Витягнути [ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]...[/ДАНІ_ДЛЯ_МИСЛИТЕЛЯ] або [DATA_FOR_THINKER]...[/DATA_FOR_THINKER]
    data_match = re.search(
        r'\[(ДАНІ_ДЛЯ_МИСЛИТЕЛЯ|DATA_FOR_THINKER)\](.*?)\[/\1\]', 
        text, 
        re.DOTALL
    )
    if data_match:
        result["data_for_thinker"] = data_match.group(2).strip()
    
    # Витягнути [КОМАНДА_ДЛЯ_СИСТЕМИ]...[/КОМАНДА_ДЛЯ_СИСТЕМИ] або [COMMAND_FOR_SYSTEM]...[/COMMAND_FOR_SYSTEM]
    command_match = re.search(
        r'\[(КОМАНДА_ДЛЯ_СИСТЕМИ|COMMAND_FOR_SYSTEM)\](.*?)\[/\1\]', 
        text, 
        re.DOTALL
    )
    if command_match:
        result["system_command"] = command_match.group(2).strip()
    
    return result


def extract_mode_and_priority(system_command: str) -> Dict[str, str]:
    """
    Витягнути РЕЖИМ та ПРИОРИТЕТ з команди системи
    Підтримує українські та англійські варіанти
    
    Returns:
        {
            "mode": "критичний" | "normal" | etc,
            "priority": "текст пріоритету"
        }
    """
    result = {}
    
    # РЕЖИМ: або MODE:
    mode_match = re.search(r'(РЕЖИМ|MODE):\s*(\S+)', system_command, re.IGNORECASE)
    if mode_match:
        result["mode"] = mode_match.group(2)
    
    # ПРИОРІТЕТ: або PRIORITY:
    priority_match = re.search(r'(ПРИОРІТЕТ|PRIORITY):\s*(.+?)(?=\n|$)', system_command, re.IGNORECASE)
    if priority_match:
        result["priority"] = priority_match.group(2).strip()
    
    return result
