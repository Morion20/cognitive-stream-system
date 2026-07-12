# 🚀 Quick Start

## Up and running in 3 minutes!

### Step 1: Install (1 min)

```powershell
cd Project-1.7
pip install -r requirements.txt
```

Or just run:
```
setup.bat
```

### Step 2: Configure (30 sec)

Make sure `.env` contains your API key:
```
DEEPSEEK_API_KEY=your-api-key-here
```

### Step 3: Launch! (30 sec)

```powershell
python run.py
```

Or:
```
start.bat
```

### Step 4: Use (1 min)

1. Open browser: http://127.0.0.1:8000
2. Enter a task in the text field
3. Click "▶️ Start"
4. Watch the cognitive stream in real time!

## 🎯 Example Tasks

### Simple
```
Develop a sorting algorithm for arrays
```

### Complex
```
Design an algorithm for optimal medicine delivery.
3 orders with different priorities and deadlines.
3 vehicles with different characteristics.
Minimize time and avoid penalties.
```

### Analytical
```
Analyze the pros and cons of microservices architecture
vs monolith for a startup with 5 developers.
```

## 🎨 What You'll See

1. **Connection status** — green indicator = WebSocket active
2. **Cognitive ticks** — each thought → action → appraisal cycle
3. **L1 Appraisal** — per-tick verification verdicts
4. **Tick counter** — current iteration
5. **Sleep phases** — periodic memory consolidation
6. **Completion** — green message when done

## 🛠️ Configuration

### Change system prompts

Edit files in `backend/prompts/`:
- `cognitive_system_en.txt` — main cognitive agent prompt
- `appraisal_en.txt` — L1 appraisal reflex
- `strategic_review_en.txt` — L3 strategic review
- `sleep_reflection_en.txt` — sleep consolidation

Restart server after changes (Ctrl+C, then `python run.py` again).

### Change parameters

File `backend/config.py`:
```python
MAX_ITERATIONS = 100000      # Soft ceiling
TEMPERATURE = 0.7             # Creativity (0.0-1.0)
SLEEP_TRIGGER_THRESHOLD = 0.50  # When to sleep
L3_REVIEW_INTERVAL = 40       # Strategic review frequency
```

## 🧪 Testing Without UI

Run the test script:
```powershell
python test_agents.py
```

See output directly in the console!

## ❓ Troubleshooting

### "ModuleNotFoundError"
```powershell
pip install -r requirements.txt
```

### "Address already in use"
Port 8000 is busy. Change in `.env`:
```
PORT=8001
```

### WebSocket won't connect
1. Verify server is running
2. Open browser console (F12) — check errors
3. Try a different browser

### API key not working
1. Check `.env` file
2. Make sure key is valid
3. Restart server after changing `.env`

## 📚 Next Steps

- Read [README.md](README.md) — full documentation
- Read [ARCHITECTURE.md](ARCHITECTURE.md) — how it works
- Experiment with prompts!
- Add your own tools in `backend/tools/`

## 💡 Tips

1. **Start with simple tasks** — understand how the system works
2. **Watch the ticks** — understand the reasoning logic
3. **Experiment with prompts** — that's where the magic is!
4. **Limit iterations** — for quick tests (5-10 iterations)

Good luck! 🚀
