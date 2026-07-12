# Testing Questions Recognition Fix

## How to Test the Fix

### Prerequisites
1. Server running: `python run.py`
2. Browser open: `http://127.0.0.1:8000`
3. English prompts are now active (automatically loaded)

### What Changed
✅ System now uses **English prompts** instead of Ukrainian
✅ Parser recognizes **both English and Ukrainian tags**
✅ Orchestrator sends **English-formatted context**
✅ Questions are **correctly recognized and parsed**

### Test Scenario 1: Basic Question Recognition

1. Start the server (if not already running)
2. Open dashboard: `http://127.0.0.1:8000`
3. Enter a task: e.g., "How to optimize a slow database?"
4. Set max iterations to 5
5. Click "Запустити" (Start)

**What You Should See:**
- Iteration #1: Thinker generates thought + question in English
- Iteration #2: Context-Manager responds with data in English
- Iteration #3: Thinker generates new thought + question in English
- Continue... system should iterate multiple times (NOT stop after 1st thought)
- Final iteration: Thinker provides conclusion WITHOUT question
- System stops naturally when no question present

**Before Fix:**
```
❌ Iteration #1: Thinker generates thought [no question recognized]
❌ System stops: "Task completed"
❌ No continuation
```

**After Fix:**
```
✅ Iteration #1: [THOUGHT_1] ... [QUESTION] What should I analyze next?
✅ Iteration #2: [DATA_FOR_THINKER] ...
✅ Iteration #3: [THOUGHT_2] ... [QUESTION] Which approach is better?
✅ Iteration #4: [DATA_FOR_THINKER] ...
✅ Iteration #5: [THOUGHT_3] Solution is: ... [no question]
✅ System stops: Task completed
```

### Test Scenario 2: Verify Ukrainian Display

1. While task is running, observe the dashboard
2. Each iteration should show two versions:
   - **English** (top): `[THOUGHT_1] ...` (agent's actual output)
   - **Ukrainian** (bottom): `[ДУМКА_1] ...` (auto-translated)

**Expected Output:**
```
┌────────────────────────────────────────┐
│ Мислитель                              │
│ Ітерація #1                            │
├────────────────────────────────────────┤
│ [THOUGHT_1] I analyzed the database... │
│ [QUESTION] What indexes are missing?   │
├────────────────────────────────────────┤
│ 🇺🇦 Українська версія:                │
│ [ДУМКА_1] Я проаналізував БД...       │
│ [ПИТАННЯ] Які індекси відсутні?       │
└────────────────────────────────────────┘
```

### Test Scenario 3: Verify Multiple Iterations

1. Use a complex task that requires multiple steps
   - Example: "Design a microservices architecture for an e-commerce platform"
   - Example: "How to migrate from monolith to microservices"
   
2. Set max iterations to 10

3. Observe the iteration counter increasing

4. Count how many iterations before system stops

**Expected Behavior:**
- Should continue 3-10 iterations (depending on complexity)
- Should NOT stop after 1st iteration
- Should show progression in thoughts
- Final iteration without question = task complete

### Test Scenario 4: Check Question Detection

In browser console (F12 → Console), you can see:
```javascript
// Search for these patterns in network requests:
POST /api/translate/thought
Body: {"text": "[THOUGHT_1] ... [QUESTION] ..."}

// If question is detected:
Success: true
// System will continue iteration

// If no question (final answer):
Success: false  (or empty question field)
// System will stop
```

### Verification Checklist

- [ ] Server starts without errors
- [ ] System uses English prompts (check API logs)
- [ ] First iteration completes successfully
- [ ] Question is detected after 1st thought
- [ ] System continues to 2nd iteration
- [ ] Multiple iterations occur (3+)
- [ ] Final iteration has no question
- [ ] System stops cleanly
- [ ] Ukrainian translations appear in UI
- [ ] No parser errors in console/logs

### Command Line Testing

Run the parser test directly:
```bash
python test_questions_recognition.py
```

Expected output:
```
[PASS] English question recognition
[PASS] Ukrainian question recognition
[PASS] No question = stop condition
[PASS] Context Manager parsing

Total: 4/4 tests passed ✓
```

### Debugging

If system still stops after 1st thought:

1. **Check logs for parser errors:**
   ```bash
   # Look for: ERROR parsing question
   # Look for: Question not found in output
   ```

2. **Check agent output format:**
   - Agents should output: `[THOUGHT_#]...[/THOUGHT]\n[QUESTION]...[/QUESTION]`
   - NOT: `[ДУМКА_#]...[/ДУМКА]\n[ПИТАННЯ]...[/ПИТАННЯ]`

3. **Verify files were updated:**
   ```bash
   grep "thinker_system_en.txt" backend/agents/thinker.py
   grep "context_manager_system_en.txt" backend/agents/context_manager.py
   grep "DATA_FOR_THINKER" backend/cycle/orchestrator.py
   ```

4. **Check parser accepts English tags:**
   ```bash
   python -c "from backend.cycle.parser import parse_thinker_output; print(parse_thinker_output('[THOUGHT_1] test [/THOUGHT][QUESTION] q? [/QUESTION]'))"
   # Should output: {'thought_number': '1', 'thought': 'test', 'question': 'q?'}
   ```

### Success Indicators

✅ **System working correctly if:**
1. Iterations continue beyond 1 (typically 3-5 for complex tasks)
2. Each iteration shows different thoughts
3. Questions are asked and answered
4. Final iteration concludes without question
5. UI shows both English and Ukrainian versions
6. No error messages in console
7. Response times are acceptable (<10 seconds per iteration)

❌ **System has issues if:**
1. Stops after 1st iteration
2. Shows same thought repeatedly
3. No questions asked
4. Parser errors in logs
5. Missing Ukrainian translations
6. Timeout errors
7. Slow response (>30 seconds per iteration)

---

## Files Modified

1. `backend/cycle/parser.py` - Now bilingual (English + Ukrainian tags)
2. `backend/agents/thinker.py` - Loads English prompts
3. `backend/agents/context_manager.py` - Loads English prompts
4. `backend/cycle/orchestrator.py` - Sends English context format

All changes are backward compatible - system still works with Ukrainian tags if agents produce them.

---

## Questions?

If system doesn't work as expected:
1. Run `python test_questions_recognition.py`
2. Check browser console for errors (F12)
3. Check server logs for exceptions
4. Verify all 4 files were updated correctly
5. Restart server: `python run.py`

---

**Status:** ✅ Ready for testing
**Test Date:** January 28, 2026
**Version:** 1.0 (with questions recognition fix)
