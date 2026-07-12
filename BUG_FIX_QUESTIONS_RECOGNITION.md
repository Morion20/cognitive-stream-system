# BUG FIX: Questions Not Recognized

## Problem
Questions were not being recognized by the system after the first thought, causing the system to consider the task complete and stop iterating. This was because:

1. **Prompts Mismatch:** 
   - English prompts use `[THOUGHT_#]`, `[QUESTION]`, `[DATA_FOR_THINKER]`, `[COMMAND_FOR_SYSTEM]` (English tags)
   - But parser only recognized Ukrainian tags: `[ДУМКА_#]`, `[ПИТАННЯ]`, `[ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]`, `[КОМАНДА_ДЛЯ_СИСТЕМИ]`

2. **Prompts Not Used:**
   - Agents were still loading Ukrainian prompts instead of English ones
   - Initial context was in Ukrainian tags

3. **Orchestrator Context:**
   - `_format_initial_context()` was sending Ukrainian tags to Thinker expecting English

## Solution

### 1. Updated Parser (`backend/cycle/parser.py`)
- Modified `parse_thinker_output()` to recognize both:
  - English: `[THOUGHT_#]...[/THOUGHT]` and `[QUESTION]...[/QUESTION]`
  - Ukrainian: `[ДУМКА_#]...[/ДУМКА]` and `[ПИТАННЯ]...[/ПИТАННЯ]`

- Modified `parse_context_manager_output()` to recognize both:
  - English: `[DATA_FOR_THINKER]...[/DATA_FOR_THINKER]` and `[COMMAND_FOR_SYSTEM]...[/COMMAND_FOR_SYSTEM]`
  - Ukrainian: `[ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]...[/ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]` and `[КОМАНДА_ДЛЯ_СИСТЕМИ]...[/КОМАНДА_ДЛЯ_СИСТЕМИ]`

- Updated `extract_mode_and_priority()` to recognize both:
  - English: `MODE:` and `PRIORITY:`
  - Ukrainian: `РЕЖИМ:` and `ПРИОРІТЕТ:`

### 2. Updated Thinker Agent (`backend/agents/thinker.py`)
- Changed from: `PROMPTS_DIR / "thinker_system.txt"` (Ukrainian)
- Changed to: `PROMPTS_DIR / "thinker_system_en.txt"` (English)

### 3. Updated Context Manager Agent (`backend/agents/context_manager.py`)
- Changed from: `PROMPTS_DIR / "context_manager_system.txt"` (Ukrainian)
- Changed to: `PROMPTS_DIR / "context_manager_system_en.txt"` (English)

### 4. Updated Orchestrator (`backend/cycle/orchestrator.py`)
- Modified `_format_initial_context()` to use English tags:
  - Changed from: `[ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]...[/ДАНІ_ДЛЯ_МИСЛИТЕЛЯ]`
  - Changed to: `[DATA_FOR_THINKER]...[/DATA_FOR_THINKER]`
  - Changed from: `[КОМАНДА_ДЛЯ_СИСТЕМИ]...[/КОМАНДА_ДЛЯ_СИСТЕМИ]`
  - Changed to: `[COMMAND_FOR_SYSTEM]...[/COMMAND_FOR_SYSTEM]`

## How It Works Now

1. **Agents receive English prompts** → Generate English format output
2. **Parser recognizes both English AND Ukrainian tags** → Compatible with legacy code
3. **Orchestrator sends English context** → Consistent data flow
4. **Questions are correctly detected** → System continues to next iteration
5. **Translation happens automatically** → Ukrainian display in UI

## Testing

Run verification:
```bash
python test_questions_recognition.py
```

Results:
```
[PASS] English question recognition
[PASS] Ukrainian question recognition  
[PASS] No question = stop condition
[PASS] Context Manager parsing

✓ ALL TESTS PASSED - System will correctly handle questions!
```

## What Changed vs What Stayed Same

### Changed:
- ✅ Parser now bilingual (English + Ukrainian tags)
- ✅ Agents now use English prompts
- ✅ Orchestrator sends English context

### Same:
- ✅ Iteration logic unchanged
- ✅ WebSocket messaging unchanged
- ✅ Frontend unchanged
- ✅ Backward compatibility maintained (still works with Ukrainian)

## Result

**Before:** Questions not recognized → Task stops after 1 thought → ❌
**After:** Questions recognized → Task continues iterating → ✅

System now correctly:
- Recognizes English questions from agents
- Continues iterating through multiple thought cycles
- Passes all 4 validation tests
- Works with both English and Ukrainian tags (backward compatible)

---

**Status:** ✅ BUG FIXED - Questions now recognized, system continues iterating
