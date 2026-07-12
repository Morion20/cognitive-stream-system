"""AppraisalLedger — deterministic bookkeeping for the metacognition levels.

L1 writes one record per appraised action. L3 reads aggregates per direction.
No LLM logic here: this is the symbolic half of the hybrid — the part that
cannot hallucinate.
"""
from __future__ import annotations

import re
from typing import Dict, List

VERDICTS = ("advanced", "neutral", "failed")


_EXIT_CODE_TOKEN_RE = re.compile(r"\[\s*exit_code\s*=\s*(-?\d+)\s*\]")
_CONTAINS_TOKEN_RE = re.compile(r'\[\s*(output_contains|stderr_contains)\s*:\s*"([^"]*)"\s*\]')
_EXTERNAL_CONTACT_TOKEN_RE = re.compile(r'\[\s*external_contact\s*:\s*"([^"]*)"\s*\]')


def _resolve_evidence_tokens(evidence: str, facts: Dict[str, object]) -> tuple:
    """Parse bracketed EVIDENCE tokens and resolve each against structured
    facts the code already computed — never against free prose. Returns
    (tokens_found, tokens_resolved). A token the model invents that doesn't
    parse at all simply isn't found; one that parses but points at a fact
    that isn't there just fails to resolve. Either way it doesn't count.
    """
    return _resolve_evidence_tokens_multi(evidence, [facts])


def _resolve_evidence_tokens_multi(evidence: str, fact_sets: List[Dict[str, object]]) -> tuple:
    """Same contract as _resolve_evidence_tokens, but each token may resolve
    against ANY fact-set in the list, not only one. Used where a claim is
    allowed to cite evidence from a short window of recent ticks instead of
    only the tick making the claim (see ground_phase_completion) — the
    non-self-token discipline is unchanged per token, the window of REAL
    facts it's checked against is just wider than "this instant".
    """
    found = 0
    resolved = 0

    for match in _EXIT_CODE_TOKEN_RE.finditer(evidence):
        found += 1
        claimed_exit_code = int(match.group(1))
        if any(
            fs.get("exit_code") is not None and claimed_exit_code == int(fs["exit_code"])
            for fs in fact_sets
        ):
            resolved += 1

    for match in _CONTAINS_TOKEN_RE.finditer(evidence):
        found += 1
        field, needle = match.group(1), match.group(2)
        key = "output" if field == "output_contains" else "stderr"
        normalized_needle = re.sub(r"\s+", " ", needle.lower())
        if len(normalized_needle) >= 3 and any(
            normalized_needle in re.sub(r"\s+", " ", str(fs.get(key, "")).lower())
            for fs in fact_sets
        ):
            resolved += 1

    # external_contact: the model claims a real network request left the
    # sandbox and reached `host`. A local write_file action has no such fact
    # to point at (facts won't carry the key at all) — that alone fails this,
    # exactly like citing exit_code against a target that never ran a command.
    for match in _EXTERNAL_CONTACT_TOKEN_RE.finditer(evidence):
        found += 1
        claimed_host = match.group(1).strip().lower()
        for fs in fact_sets:
            contact = fs.get("external_contact") or {}
            real_host = str(contact.get("host") or "").lower()
            if (contact.get("reached") and claimed_host and real_host
                    and (claimed_host in real_host or real_host in claimed_host)):
                resolved += 1
                break

    return found, resolved


def ground_appraisal(appraisal: Dict[str, str], facts: Dict[str, object]) -> Dict[str, str]:
    """Enforce the non-self-token rule: advanced/failed require EVIDENCE that
    is a structured REFERENCE to a fact the code already computed — never
    free prose the model asserts about itself.

    Why a reference instead of "quote verbatim, we promise we'll check": a
    generator asked to be a more careful citer is still the same generator —
    it can paraphrase, round, or drop a detail through ordinary semantic
    compression, no bad intent required. Chasing that with sharper prompt
    wording never closes the gap; it just moves where the next paraphrase
    slips through. A bracketed reference sidesteps the problem instead of
    disciplining it: the model only has to POINT at exit_code/output/stderr,
    and the code — not the model — decides whether the pointer is real.

    facts: {"exit_code": int|None, "output": str, "stderr": str,
    "external_contact": {"attempted": bool, "host": str|None, "reached": bool}}
    — computed by the environment layer, never by the model being judged.
    external_contact is the closure for a specific proven gap: a local
    write_file "RFQ sent" claim used to ground itself on exit_code=0, which
    only proves a file exists, not that anyone outside the sandbox saw it.

    An ungrounded verdict is downgraded to neutral, not discarded: the
    model's judgment survives as an unverified hypothesis, not as proof.
    """
    verdict = appraisal.get("verdict", "neutral")
    if verdict not in {"advanced", "failed"}:
        return appraisal

    evidence = appraisal.get("evidence", "").strip()
    found, resolved = _resolve_evidence_tokens(evidence, facts)

    if found > 0 and found == resolved:
        grounded = dict(appraisal)
        grounded["evidence_tokens_resolved"] = resolved
        return grounded

    grounded = dict(appraisal)
    grounded["evidence_tokens_resolved"] = resolved
    grounded["verdict"] = "neutral"
    if found == 0:
        reason = ('no structured EVIDENCE token — cite [exit_code=N], '
                  '[output_contains:"..."] or [stderr_contains:"..."]')
    else:
        reason = f"only {resolved}/{found} EVIDENCE tokens verified against real facts"
    grounded["note"] = (
        f"[UNGROUNDED, downgraded from {verdict} — {reason}] {appraisal.get('note', '')}"
    ).strip()
    return grounded


# ── L3 non-self-token gate ───────────────────────────────────────────────────
# L1's gate checks a QUOTE against RESULT text (needs substring matching).
# L3's ground truth is already STRUCTURED (the ledger's aggregate() dict), so
# the check is stronger: not just "did you quote something real" but "does
# your cited number match the real count, does the direction you named exist,
# does your recommendation ignore something already refuted". None of this is
# semantic — it's cross-referencing prose against data the code already holds.

_COUNT_NUMBER_RE = re.compile(r"(?<!\d)(\d+)(?!\s*%)")


def _token_roots(text: str, min_len: int = 4) -> set:
    """4-char token roots — absorbs plurals/inflection (script/scripts,
    delegate/delegation). Splits snake_case/underscores first, or a whole
    hyphenated identifier hides from comparison as a single opaque token."""
    tokens = re.findall(r"[a-z0-9]+", text.replace("_", " ").lower())
    return {t[:min_len] for t in tokens if len(t) > 2}


def _best_direction_match(label: str, known_keys: List[str]) -> str | None:
    """Closest known aggregate direction to a referenced label, or None if
    nothing is close enough — the referent-check analogue of ground_appraisal's
    substring match, but against direction labels instead of RESULT text."""
    label_roots = _token_roots(label)
    if not label_roots:
        return None
    best_key, best_score = None, 0.0
    for key in known_keys:
        key_roots = _token_roots(key)
        if not key_roots:
            continue
        inter = label_roots & key_roots
        jaccard = len(inter) / len(label_roots | key_roots)
        smaller = min(len(label_roots), len(key_roots))
        # Containment only counts when the overlap is more than one shared
        # generic word — direction labels are short (2-3 roots), so a single
        # boilerplate word ("joint", "system") already looks like 1/2 = 0.5
        # full containment without meaning the labels refer to the same
        # thing (proven by "hip joint" false-matching "shoulder joint").
        # Single-root labels are the exception: there IS nothing else to
        # require overlap on.
        containment = (len(inter) / smaller) if (smaller == 1 or len(inter) >= 2) else 0.0
        score = max(jaccard, containment)
        if score > best_score:
            best_key, best_score = key, score
    return best_key if best_score >= 0.5 else None


def _extract_count_numbers(text: str) -> List[int]:
    """Bare integers, excluding percentages. A percentage is a different
    class of claim (a business/backtest metric) this check doesn't validate —
    only counts that could plausibly come from the ledger aggregate."""
    return [int(match) for match in _COUNT_NUMBER_RE.findall(text)]


def ground_phase_completion(
    phase_name: str,
    claimed_directions: List[str],
    evidence: str,
    aggregate: Dict[str, Dict],
    facts: Dict[str, object],
    fact_history: List[Dict[str, object]] | None = None,
) -> Dict[str, object]:
    """Non-self-declared phase completion — the judge L1/L3 don't have.

    L1 asks "is this one tick's claim true." L3 asks "is this ~40-tick window
    healthy." Neither ever asks "has a whole named body of work actually,
    provably finished" — so an honest system can run forever producing
    individually-grounded documents without the plan ever converging. This
    closes that gap the same way every other gate in this file does: the
    model can propose a phase is done; only the code decides.

    Two independent checks, both must hold, no partial credit:
    1. EVIDENCE must resolve at least 2 tokens against real facts — the
       claiming tick's own facts, OR facts from a short window of recent
       L1-grounded ticks passed in fact_history (see orchestrator's
       recent_verified_facts). Real verification and the writeup that claims
       it are usually two different ticks (run the audit, then report it) —
       requiring both to fall on the same tick just taught the model to
       leave the mechanism unused, not to combine them. Reaching back a few
       ticks keeps the discipline (every cited token still resolves against
       a REAL fact the code computed, never prose) while matching how the
       work actually happens.
    2. Every constituent direction named must already have real advanced
       history in the ledger — not just be listed in this tick's prose.

    Deliberately does NOT try to judge whether the verification was the
    RIGHT verification (that's the semantic-entailment trap from the L3
    'hidden premises' design — no formal parser can tell if an audit script
    actually proves what it claims). This raises the floor, not the ceiling.
    """
    problems: List[str] = []
    if not phase_name:
        problems.append("no phase name given")
    if not claimed_directions:
        problems.append("no constituent directions named")

    fact_sets = [facts] + [
        entry["facts"] for entry in (fact_history or [])
        if isinstance(entry, dict) and isinstance(entry.get("facts"), dict)
    ]
    found, resolved = _resolve_evidence_tokens_multi(evidence, fact_sets)
    if resolved < 2:
        problems.append(
            f"only {resolved} verification token(s) resolved against real facts "
            f"(checked this tick plus {len(fact_sets) - 1} recent verified tick(s)) — "
            "phase claims need at least 2 (a routine action rarely has more than "
            "one real fact to cite; a genuine cross-check usually does)"
        )

    matched_directions: List[str] = []
    for label in claimed_directions:
        matched = _best_direction_match(label, list(aggregate.keys()))
        if matched is None:
            problems.append(f"direction '{label}' not found in the ledger — cannot verify it happened")
            continue
        if aggregate[matched]["advanced"] == 0:
            problems.append(f"direction '{matched}' has zero advanced verdicts in the ledger")
            continue
        matched_directions.append(matched)

    return {
        "phase_name": phase_name,
        "verified": not problems,
        "matched_directions": matched_directions,
        "evidence_tokens_resolved": resolved,
        "problems": problems,
    }


def ground_strategic_review(
    review: Dict[str, object],
    aggregate: Dict[str, Dict],
    disputed_facts: List[Dict[str, str]],
) -> Dict[str, object]:
    """Non-self-token gate for L3, one level above ground_appraisal.

    Three checks, all against data the code already holds exactly — none of
    them ask "is L3's judgment good" (semantic, unanswerable cheaply); all of
    them ask "is L3's judgment consistent with facts the code already has":

    1. Referent check: a killed direction must exist in the aggregates L3 was
       given. A direction that doesn't match anything is dropped, not trusted —
       killing something that isn't there is noise, not signal.
    2. Numeric citation: a count L3 cites for a real direction must be close
       to that direction's real aggregate. A mismatch is flagged and annotated,
       but NOT dropped — incidental numbers ("3 windows", a strategy's own
       name like "RSI 30/70") can look like a bad citation without being one,
       so this stays a soft signal, unlike the referent check.
    3. Ignored dispute: a NEXT_BET must not closely match content the memory
       graph already marked disputed/superseded. If it does, L3 is quietly
       recommending a path already refuted — flagged and annotated, not
       silently trusted.

    Any flag lowers CONFIDENCE (a review with a caught fabrication is
    objectively less trustworthy) but review['diagnosis'] and ['verdict'] are
    left untouched — the qualitative judgment may still be right even when a
    specific citation was sloppy.
    """
    known_keys = list(aggregate.keys())
    flags: List[str] = []

    grounded_kill_list: List[str] = []
    for entry in review.get("kill_list", []):
        direction_label, _, reason = entry.partition(":")
        direction_label = direction_label.strip()
        reason = reason.strip() or entry

        matched = _best_direction_match(direction_label, known_keys)
        if matched is None:
            flags.append(
                f"HALLUCINATED_DIRECTION: kill_list referenced '{direction_label}' "
                "— not in this window's evidence"
            )
            continue  # drop: killing something that isn't there is noise

        stats = aggregate[matched]
        real_total = stats["advanced"] + stats["neutral"] + stats["failed"]
        real_counts = {stats["advanced"], stats["neutral"], stats["failed"], real_total}
        cited = _extract_count_numbers(reason)
        if cited and not any(abs(n - r) <= 1 for n in cited for r in real_counts):
            flags.append(
                f"UNGROUNDED_NUMBER: kill_list for '{matched}' cites {cited} — "
                f"real counts are {sorted(real_counts)}"
            )
            entry = f"{entry} [UNVERIFIED NUMBERS]"
        grounded_kill_list.append(entry)

    grounded_next_bets: List[str] = []
    for bet in review.get("next_bets", []):
        bet_roots = _token_roots(bet)
        conflict = None
        if bet_roots:
            for fact in disputed_facts:
                fact_roots = _token_roots(fact.get("content", ""))
                if not fact_roots:
                    continue
                inter = bet_roots & fact_roots
                if len(inter) >= 3 and len(inter) / min(len(bet_roots), len(fact_roots)) >= 0.35:
                    conflict = fact
                    break
        if conflict is not None:
            status = conflict.get("status", "disputed")
            flags.append(
                f"IGNORED_DISPUTE: next_bet conflicts with {status} memory: "
                f"'{conflict.get('content', '')[:80]}'"
            )
            bet = f"{bet} [CONFLICTS WITH {status.upper()} MEMORY]"
        grounded_next_bets.append(bet)

    grounded = dict(review)
    grounded["kill_list"] = grounded_kill_list
    grounded["next_bets"] = grounded_next_bets
    grounded["grounding_flags"] = flags
    if flags:
        try:
            confidence = float(review.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        grounded["confidence"] = f"{max(0.1, confidence * 0.7):.2f}"
    return grounded


class AppraisalLedger:
    """Accumulates L1 verdicts and aggregates them per work direction."""

    MAX_RECORDS = 500

    def __init__(self):
        self._records: List[Dict] = []

    # ── Write ────────────────────────────────────────────────────────────────

    def record(self, tick: int, direction: str, verdict: str, note: str = ""):
        verdict = verdict.strip().lower()
        if verdict not in VERDICTS:
            verdict = "neutral"
        direction = " ".join(direction.strip().split())[:60] or "unlabeled"
        self._records.append({
            "tick": tick,
            "direction": direction,
            "verdict": verdict,
            "note": note.strip()[:200],
        })
        if len(self._records) > self.MAX_RECORDS:
            self._records = self._records[-self.MAX_RECORDS:]

    # ── Read ─────────────────────────────────────────────────────────────────

    def known_directions(self, limit: int = 8) -> List[str]:
        """Most recently used direction labels — fed to L1 so labels stay stable."""
        seen: List[str] = []
        for record in reversed(self._records):
            if record["direction"] not in seen:
                seen.append(record["direction"])
            if len(seen) >= limit:
                break
        return seen

    def aggregate(self, since_tick: int = 0) -> Dict[str, Dict]:
        """Per-direction stats for records at or after since_tick."""
        stats: Dict[str, Dict] = {}
        for record in self._records:
            if record["tick"] < since_tick:
                continue
            entry = stats.setdefault(record["direction"], {
                "advanced": 0, "neutral": 0, "failed": 0,
                "first_tick": record["tick"], "last_tick": record["tick"],
                "last_note": "",
            })
            entry[record["verdict"]] += 1
            entry["first_tick"] = min(entry["first_tick"], record["tick"])
            entry["last_tick"] = max(entry["last_tick"], record["tick"])
            if record["note"]:
                entry["last_note"] = record["note"]
        return stats

    def summary_block(self, since_tick: int = 0) -> str:
        """Human/LLM-readable aggregate block for the L3 prompt and dashboard."""
        stats = self.aggregate(since_tick)
        if not stats:
            return "- no appraised actions in this window"

        lines = []
        # Tunnels first: most actions with least validated progress
        def tunnel_score(item):
            _, e = item
            total = e["advanced"] + e["neutral"] + e["failed"]
            return (-(total - e["advanced"] * 3), -total)

        for direction, entry in sorted(stats.items(), key=tunnel_score):
            total = entry["advanced"] + entry["neutral"] + entry["failed"]
            lines.append(
                f"- {direction}: actions={total} advanced={entry['advanced']} "
                f"neutral={entry['neutral']} failed={entry['failed']} "
                f"ticks={entry['first_tick']}–{entry['last_tick']}"
                + (f" | last: {entry['last_note']}" if entry["last_note"] else "")
            )
        return "\n".join(lines)

    def count(self) -> int:
        return len(self._records)

    # ── Persistence ──────────────────────────────────────────────────────────

    def to_list(self) -> List[Dict]:
        return list(self._records)

    def load(self, records: List[Dict]):
        self._records = [
            r for r in records
            if isinstance(r, dict) and "tick" in r and "direction" in r and "verdict" in r
        ][-self.MAX_RECORDS:]
