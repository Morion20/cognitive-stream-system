let ws = null;
let isRunning = false;
let isPaused = false;
let currentFilter = 'all';
const renderedEventKeys = new Set();
const RENDERED_KEYS_CAP = 500; // prevent unbounded memory growth on long sessions
const filterCounts = { all: 0, thought: 0, sense: 0, action: 0, sleep: 0, user: 0, external: 0 };
const API_BASE_URL = window.location.origin;
const WS_BASE_URL = `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}`;

let stats = {
    iteration: 0,
    maxIterations: 50,
    thoughts: 0,
    senses: 0,
    sleepEvents: 0,
    actions: 0,
    visibleMessages: 0,
    activeNodes: 0,
    unresolved: 0,
    memoryItems: 0,
    phase: 'idle',
    lastOutward: '',
    stopReason: '',
    lastCompletionSignal: '',
    completionSignals: 0,
    selfState: {
        identity: 'continuous cognitive stream',
        current_mode: 'exploration',
        dominant_need: 'orientation',
        tension: 0,
        commitment: '',
        recent_failure_pattern: 'none'
    },
    survivability: {
        status: 'stable',
        risk: 0,
        dominant_need: 'orientation',
        dominant_need_delta: 0,
        stalled_ticks: 0,
        last_success_tick: 0,
        intervention: 'none',
        notes: 'system is stable'
    },
    persistentMemory: {
        recall: '',
        sleep_summary: '',
        stats: {
            available: false,
            total_records: 0,
            last_stored: 0,
            last_archived: 0
        }
    },
    environment: {
        mode: 'act',
        affordances: [],
        last_result: '',
        wsl_distro: '',
        wsl_user: '',
        wsl_cwd: '',
        last_command: ''
    },
    needs: {
        coherence: 0,
        novelty: 0,
        agency: 0,
        continuity: 0,
        orientation: 0,
        relation: 0,
        integration: 0
    },
    metrics: {
        novelty: 0,
        uncertainty: 0,
        sleep_pressure: 0,
        context_load: 0
    }
};

const EVENT_LABELS = {
    thought: 'Потік',
    sense: 'Сенсор',
    action: 'Дія',
    sleep: 'Сон',
    system: 'Система',
    user: 'Користувач'
};

function connectWebSocket() {
    ws = new WebSocket(`${WS_BASE_URL}/ws`);

    ws.onopen = () => {
        updateConnectionStatus(true);
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        handleWebSocketMessage(data);
    };

    ws.onclose = () => {
        updateConnectionStatus(false);
        setTimeout(connectWebSocket, 3000);
    };

    ws.onerror = () => {
        updateConnectionStatus(false);
    };
}

function updateConnectionStatus(connected) {
    const dot = document.getElementById('wsDot');
    const text = document.getElementById('wsStatusText');

    dot.classList.toggle('connected', connected);
    text.textContent = connected ? 'Підключено' : 'Відключено';
}

function handleWebSocketMessage(data) {
    switch (data.type) {
        case 'connected':
            break;
        case 'iteration':
            addEventCard(data);
            updateStatsFromEvent(data);
            break;
        case 'complete':
            handleComplete(data);
            break;
        default:
            break;
    }
}

function inferEventKind(data) {
    const parsed = data.parsed || {};
    if (parsed.event_kind) {
        return parsed.event_kind;
    }
    if (data.agent === 'Сон') {
        return 'sleep';
    }
    if (data.agent === 'Сенсор') {
        return 'sense';
    }
    return 'thought';
}

// --- stream windowing state ---
// visibleWindow = how many cards are kept in the live DOM (Infinity = show all).
// eventBuffer keeps the full (capped) history so "Показати всі" / window changes
// can rebuild the stream without re-fetching.
let visibleWindow = 20;
const eventBuffer = [];
const MAX_BUFFER = 1500; // cap buffer to avoid unbounded memory on long sessions

function capBuffer() {
    if (eventBuffer.length > MAX_BUFFER) {
        eventBuffer.splice(0, eventBuffer.length - MAX_BUFFER);
    }
}

function cardMatchesFilter(card, filter) {
    if (filter === 'all') return true;
    if (filter === 'external') return card.getAttribute('data-external') === '1';
    return card.getAttribute('data-kind') === filter;
}

function applyFilterHidden(card) {
    card.classList.toggle('hidden', !cardMatchesFilter(card, currentFilter));
}

function appendToStream(card) {
    const output = document.getElementById('output');
    if (output.querySelector('.empty-state')) {
        output.innerHTML = '';
    }
    output.appendChild(card);
    enforceWindow();
    output.scrollTop = output.scrollHeight;
}

function enforceWindow() {
    if (visibleWindow === Infinity) return;
    const output = document.getElementById('output');
    const cards = output.querySelectorAll('.event-card');
    const excess = cards.length - visibleWindow;
    for (let i = 0; i < excess; i++) {
        cards[i].remove(); // drop oldest first (document order)
    }
}

function buildEventCard(data) {
    const parsed = data.parsed || {};
    const eventKind = inferEventKind(data);

    const card = document.createElement('article');
    card.className = `event-card ${eventKind}`;
    card.setAttribute('data-kind', eventKind);
    if (parsed.outward) {
        card.setAttribute('data-external', '1');
    }

    const title = EVENT_LABELS[eventKind] || data.agent;
    const thoughtType = parsed.thought_type || parsed.sleep_stage || 'tick';
    const body = formatEventBody(data, eventKind);
    const reason = parsed.reason ? `<div class="meta-box"><strong>Причина</strong>${escapeHtml(parsed.reason)}</div>` : '<div class="meta-box"><strong>Причина</strong>н/д</div>';
    const outward = parsed.outward ? `<div class="meta-box"><strong>Зовнішній меседж</strong>${escapeHtml(parsed.outward)}</div>` : '<div class="meta-box"><strong>Зовнішній меседж</strong>немає</div>';
    const activeNodes = renderTagList('Активні вузли', parsed.active_nodes || []);
    const unresolved = renderTagList('Невирішене', parsed.unresolved || []);
    const stateBox = renderSelfStateMeta(parsed.self_state || {}, parsed.needs || {});
    const persistentMemoryBox = renderPersistentMemoryMeta(parsed.persistent_memory || {});
    const environmentBox = renderEnvironmentMeta(parsed.environment || {}, parsed);

    // Determine whether verbose meta should be shown (persisted in localStorage)
    const showVerbose = (function(){
        try { return localStorage.getItem('showVerboseMeta') === 'true'; } catch(e){ return false; }
    })();

    const metaHtml = (function(){
        let html = '';
        html += reason + outward;
        if (showVerbose) {
            html += stateBox + persistentMemoryBox + environmentBox + activeNodes + unresolved;
        }
        return html;
    })();

    card.innerHTML = `
        <div class="event-header">
            <div class="event-title-wrap">
                <div class="event-title">${escapeHtml(title)}</div>
                <div class="event-chip">${escapeHtml(thoughtType)}</div>
            </div>
            <div class="event-counter">Такт ${data.iteration}</div>
        </div>
        <div class="event-body">${body}</div>
        <div class="event-meta">
            ${metaHtml}
        </div>
    `;

    return { card, eventKind, hasExternal: !!parsed.outward };
}

function addEventCard(data) {
    const eventKey = buildEventKey(data);

    if (renderedEventKeys.has(eventKey)) {
        return;
    }
    renderedEventKeys.add(eventKey);
    // Cap the set to prevent unbounded memory growth on long sessions
    if (renderedEventKeys.size > RENDERED_KEYS_CAP) {
        const iter = renderedEventKeys.values();
        // Drop oldest ~20% of entries
        const dropCount = Math.floor(RENDERED_KEYS_CAP * 0.2);
        for (let i = 0; i < dropCount; i++) {
            renderedEventKeys.delete(iter.next().value);
        }
    }

    const { card, eventKind, hasExternal } = buildEventCard(data);
    eventBuffer.push({ kind: 'event', data });
    capBuffer();

    applyFilterHidden(card);
    appendToStream(card);

    // Incremental filter badge counting (avoids O(n) DOM scan)
    filterCounts.all += 1;
    if (filterCounts[eventKind] !== undefined) filterCounts[eventKind] += 1;
    if (hasExternal) filterCounts.external += 1;
    updateFilterBadgeDOM();
}

// Full rebuild of the visible stream from the buffer, respecting visibleWindow
// and the active filter. Used when the window size changes or verbose toggles.
function renderStream() {
    const output = document.getElementById('output');
    output.innerHTML = '';

    const start = visibleWindow === Infinity ? 0 : Math.max(0, eventBuffer.length - visibleWindow);
    const slice = eventBuffer.slice(start);

    if (!slice.length) {
        output.innerHTML = `
            <div class="empty-state">
                <div>
                    <div class="empty-state-icon">🧠</div>
                    <div>Після запуску тут з’являться когнітивні такти, сенсорні знімки й фази сну.</div>
                </div>
            </div>
        `;
        return;
    }

    slice.forEach((entry) => {
        const card = buildCardFromEntry(entry);
        if (card) {
            applyFilterHidden(card);
            output.appendChild(card);
        }
    });
    output.scrollTop = output.scrollHeight;
}

function buildCardFromEntry(entry) {
    if (entry.kind === 'event') return buildEventCard(entry.data).card;
    if (entry.kind === 'user') return buildUserCard(entry.info);
    if (entry.kind === 'complete') return buildCompleteCard(entry.data);
    return null;
}

function setVisibleWindow(value) {
    visibleWindow = (value === 'all') ? Infinity : (parseInt(value, 10) || 20);
    try { localStorage.setItem('streamWindow', value); } catch (e) {}
    renderStream();
}

function formatEventBody(data, eventKind) {
    const parsed = data.parsed || {};

    if (eventKind === 'thought') {
        return escapeHtml(parsed.thought || data.output);
    }

    return `<pre style="white-space: pre-wrap; font-family: inherit;">${escapeHtml(parsed.thought || data.output || '')}</pre>`;
}

function renderTagList(title, items) {
    if (!items.length) {
        return `<div class="meta-box"><strong>${title}</strong>немає</div>`;
    }

    const tags = items.map((item) => `<span class="tag">${escapeHtml(item)}</span>`).join('');
    return `<div class="meta-box"><strong>${title}</strong><div class="meta-list">${tags}</div></div>`;
}

function renderSelfStateMeta(selfState, needs) {
    const dominantNeed = selfState.dominant_need || 'orientation';
    const currentMode = selfState.current_mode || 'exploration';
    const commitment = selfState.commitment || 'немає commitment';
    const tension = Number(selfState.tension || 0).toFixed(2);
    const needValue = Number(needs[dominantNeed] || 0).toFixed(2);

    return `
        <div class="meta-box"><strong>Внутрішній стан</strong>mode=${escapeHtml(currentMode)}; dominant_need=${escapeHtml(dominantNeed)}; tension=${escapeHtml(tension)}; need=${escapeHtml(needValue)}<div style="margin-top:8px; color: var(--muted);">${escapeHtml(commitment)}</div></div>
    `;
}

function renderPersistentMemoryMeta(persistentMemory) {
    const stats = persistentMemory.stats || {};
    const totalRecords = Number(stats.total_records || 0);
    const lastStored = Number(stats.last_stored || 0);
    const recall = persistentMemory.recall || '';

    if (!totalRecords && !lastStored && !recall) {
        return '<div class="meta-box"><strong>Постійна пам’ять</strong>ще не активована в цьому такті</div>';
    }

    return `
        <div class="meta-box"><strong>Постійна пам’ять</strong>records=${totalRecords}; stored=${lastStored}<div style="margin-top:8px; color: var(--muted);">${escapeHtml(truncateText(recall || persistentMemory.sleep_summary || 'немає', 180))}</div></div>
    `;
}

function renderEnvironmentMeta(environment, parsed) {
    const mode = environment.mode || parsed.action_mode || 'act';
    const target = parsed.action_target || 'none';
    const stage = parsed.action_stage || 'none';
    const status = parsed.action_status || 'none';
    const command = parsed.action_command || environment.last_command || '';
    const lastResult = environment.last_result || '';

    if (target === 'none' && !lastResult) {
        return '<div class="meta-box"><strong>Світ дії</strong>цього такту не торкались</div>';
    }

    return `
        <div class="meta-box"><strong>Світ дії</strong>mode=${escapeHtml(mode)}; target=${escapeHtml(target)}; stage=${escapeHtml(stage)}; status=${escapeHtml(status)}<div style="margin-top:8px; color: var(--muted);">${escapeHtml(truncateText(command || lastResult || 'немає', 180))}</div></div>
    `;
}

function updateStatsFromEvent(data) {
    const parsed = data.parsed || {};
    const eventKind = inferEventKind(data);

    stats.iteration = data.iteration;

    if (eventKind === 'thought') {
        stats.thoughts += 1;
        stats.phase = parsed.phase || 'awake';
    }
    if (eventKind === 'sense') {
        stats.senses += 1;
        stats.phase = 'awake';
    }
    if (eventKind === 'sleep') {
        stats.sleepEvents += 1;
        stats.phase = 'sleep';
    }
    if (eventKind === 'action') {
        stats.actions += 1;
        stats.phase = parsed.phase || 'awake';
    }

    if (parsed.visibility === 'external') {
        stats.visibleMessages += 1;
    }
    if (typeof parsed.active_node_count === 'number') {
        stats.activeNodes = parsed.active_node_count;
    }
    if (typeof parsed.unresolved_count === 'number') {
        stats.unresolved = parsed.unresolved_count;
    }
    if (typeof parsed.memory_count === 'number') {
        stats.memoryItems = parsed.memory_count;
    }
    if (parsed.metrics) {
        stats.metrics = {
            novelty: Number(parsed.metrics.novelty || 0),
            uncertainty: Number(parsed.metrics.uncertainty || 0),
            sleep_pressure: Number(parsed.metrics.sleep_pressure || 0),
            context_load: Number(parsed.metrics.context_load || 0)
        };
    }
    if (parsed.self_state) {
        stats.selfState = {
            identity: parsed.self_state.identity || stats.selfState.identity,
            current_mode: parsed.self_state.current_mode || stats.selfState.current_mode,
            dominant_need: parsed.self_state.dominant_need || stats.selfState.dominant_need,
            tension: Number(parsed.self_state.tension || stats.selfState.tension || 0),
            commitment: parsed.self_state.commitment || stats.selfState.commitment,
            recent_failure_pattern: parsed.self_state.recent_failure_pattern || stats.selfState.recent_failure_pattern
        };
    }
    if (parsed.needs) {
        stats.needs = normalizeNeeds(parsed.needs);
    }
    if (parsed.survivability) {
        stats.survivability = normalizeSurvivability(parsed.survivability);
    }
    if (parsed.persistent_memory) {
        stats.persistentMemory = normalizePersistentMemory(parsed.persistent_memory);
    }
    if (parsed.environment) {
        stats.environment = normalizeEnvironment(parsed.environment);
    }
    if (parsed.outward) {
        stats.lastOutward = parsed.outward;
    }

    // ritual/confession handling
    if (parsed.thought_type === 'confession' || parsed.thought_type === 'ritual') {
        addConfessionToLog(parsed);
    }

    requestStatsFlush();
    document.getElementById('systemStatus').textContent = eventKind === 'sleep' ? 'Сон' : 'Активно';
    document.getElementById('infoStatus').textContent = eventKind === 'sleep' ? 'Сон' : 'Активно';
    document.getElementById('phaseStatus').textContent = stats.phase;
    document.getElementById('systemMode').textContent = data.agent;
    // Bridge status
    if (parsed.bridge) {
        const pill = document.getElementById('bridgePill');
        const dot = document.getElementById('bridgeDot');
        const text = document.getElementById('bridgeStatusText');
        if (parsed.bridge.pending) {
            const waitTicks = (parsed.bridge.current_tick || 0) - (parsed.bridge.sent_tick || 0);
            pill.style.display = 'inline-flex';
            dot.className = 'status-dot';
            dot.style.background = '#f59e0b';
            text.textContent = `OpenCode: працює (${waitTicks} тактів)`;
        } else if (parsed.bridge.last_response) {
            pill.style.display = 'inline-flex';
            dot.className = 'status-dot connected';
            text.textContent = 'OpenCode: відповів';
            // fade after 3 seconds
            setTimeout(() => { pill.style.display = 'none'; }, 3000);
        } else {
            pill.style.display = 'none';
        }
    }
}

// Approvals UI removed (approval flow deprecated)

function addConfessionToLog(parsed) {
    const box = document.getElementById('confessionList');
    const hrBox = document.getElementById('higherReferenceBox');
    const confession = parsed.confession || parsed.thought || parsed.ritual_raw || '';
    const ref = (parsed.higher_reference && parsed.higher_reference.text) || '';

    if (confession) {
        const entry = document.createElement('div');
        entry.style.marginBottom = '8px';
        entry.innerHTML = `<strong>${escapeHtml((parsed.agent || 'Ритуал'))}</strong>: ${escapeHtml(truncateText(confession, 240))}`;

        if (box.textContent && box.textContent.trim() === 'Немає сповідей.') {
            box.innerHTML = '';
        }
        box.prepend(entry);
    }

    if (ref) {
        hrBox.textContent = truncateText(ref, 400);
    }
}

function buildCompleteCard(data) {
    const result = data.result || {};
    const finalState = result.state || {};
    const summaryCard = document.createElement('article');

    summaryCard.className = 'event-card system';
    summaryCard.setAttribute('data-kind', 'system');
    summaryCard.innerHTML = `
        <div class="event-header">
            <div class="event-title-wrap">
                <div class="event-title">Сесію завершено</div>
                <div class="event-chip">complete</div>
            </div>
            <div class="event-counter">Такт ${result.iterations || stats.iteration}</div>
        </div>
        <div class="event-body">Виконано ${result.iterations || stats.iteration} тактів. Потік: ${finalState.thoughts || stats.thoughts}, сенсор: ${finalState.senses || stats.senses}, подій сну: ${finalState.sleep_events || stats.sleepEvents}.</div>
        <div class="event-meta">
            <div class="meta-box"><strong>Фаза</strong>${escapeHtml(finalState.current_phase || stats.phase)}</div>
            <div class="meta-box"><strong>Буфер сну</strong>${escapeHtml(String(finalState.memory_items || stats.memoryItems))}</div>
            <div class="meta-box"><strong>Останній інсайт</strong>${escapeHtml(finalState.last_outward || stats.lastOutward || 'немає')}</div>
            <div class="meta-box"><strong>Причина зупинки</strong>${escapeHtml(result.stop_reason || finalState.stop_reason || stats.stopReason || 'немає')}</div>
        </div>
    `;

    return summaryCard;
}

function handleComplete(data) {
    const card = buildCompleteCard(data);
    eventBuffer.push({ kind: 'complete', data });
    capBuffer();
    applyFilterHidden(card);
    appendToStream(card);

    isRunning = false;
    isPaused = false;
    updateButtons();

    stats.phase = finalState.current_phase || stats.phase;
    stats.stopReason = result.stop_reason || finalState.stop_reason || stats.stopReason;
    requestStatsFlush();
    document.getElementById('systemStatus').textContent = 'Завершено';
    document.getElementById('infoStatus').textContent = 'Завершено';
    document.getElementById('phaseStatus').textContent = stats.phase;
    document.getElementById('systemMode').textContent = 'Complete';
}

async function startTask() {
    // If paused, resume instead
    if (isPaused) {
        await resumeTask();
        return;
    }

    const task = document.getElementById('taskInput').value.trim();

    if (!task) {
        alert('Введіть задачу для циклу.');
        return;
    }

    // Don't clear output on restore — loadHistory() will refresh cleanly
    const statusCheck = await fetch(`${API_BASE_URL}/api/task/history`);
    const statusData = await statusCheck.json();
    const hasHistory = Array.isArray(statusData.history) && statusData.history.length > 0;
    
    if (!hasHistory) {
        clearOutput();  // only clear for truly fresh starts
    }

    const maxIterations = parseInt(document.getElementById('maxIterations').value, 10);
    const temperature = parseFloat(document.getElementById('temperature').value);
    const use8k = document.getElementById('use8k').checked;
    const useJson = document.getElementById('useJson').checked;
    const promptMode = document.getElementById('compactMode').checked ? 'compact' : 'normal';
    const environmentMode = document.getElementById('environmentMode').value;

    stats.maxIterations = maxIterations;
    requestStatsFlush();

    try {
        const response = await fetch(`${API_BASE_URL}/api/task/start`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                task,
                max_iterations: maxIterations,
                temperature,
                use_8k_tokens: use8k,
                use_json_mode: useJson,
                prompt_mode: promptMode,
                environment_mode: environmentMode
            })
        });

        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.detail || data.message || 'Старт не вдався');
        }

        if (data.success) {
            isRunning = true;
            isPaused = false;
            updateButtons();
            document.getElementById('systemStatus').textContent = 'Запущено';
            document.getElementById('infoStatus').textContent = 'Запущено';
            document.getElementById('systemMode').textContent = `Running (${promptMode}/${environmentMode})`;
            // Reload history to show previous ticks on dashboard
            if (hasHistory) {
                loadHistory();
            }
        }
    } catch (error) {
        alert(`Помилка запуску: ${error.message}`);
    }
}

async function stopTask() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/task/stop`, { method: 'POST' });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || 'Не вдалося зупинити цикл');
        }

        if (data.success) {
            isRunning = false;
            isPaused = false;
            updateButtons();
            document.getElementById('systemStatus').textContent = 'Зупинено';
            document.getElementById('infoStatus').textContent = 'Зупинено';
            document.getElementById('systemMode').textContent = 'Stopped';
        }
    } catch (error) {
        alert(`Помилка зупинки: ${error.message}`);
    }
}

async function pauseTask() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/task/pause`, { method: 'POST' });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || 'Не вдалося призупинити цикл');
        }

        if (data.success) {
            isPaused = true;
            updateButtons();
            document.getElementById('systemStatus').textContent = 'Пауза';
            document.getElementById('infoStatus').textContent = 'Пауза';
            document.getElementById('systemMode').textContent = 'Paused';
        }
    } catch (error) {
        alert(`Помилка паузи: ${error.message}`);
    }
}

async function resumeTask() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/task/resume`, { method: 'POST' });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || 'Не вдалося відновити цикл');
        }

        if (data.success) {
            isPaused = false;
            updateButtons();
            document.getElementById('systemStatus').textContent = 'Активно';
            document.getElementById('infoStatus').textContent = 'Активно';
            document.getElementById('systemMode').textContent = 'Running';
        }
    } catch (error) {
        alert(`Помилка відновлення: ${error.message}`);
    }
}

async function loadStatus() {
    // Skip polling when WebSocket is live — we get real-time updates
    if (ws && ws.readyState === WebSocket.OPEN) return;

    try {
        const response = await fetch(`${API_BASE_URL}/api/task/status`);
        const data = await response.json();

        isRunning = Boolean(data.running);
            stats.iteration = Number(data.iteration || 0);
            // reflect paused state from server if provided
            isPaused = Boolean(data.is_paused || data.paused || false);

        if (data.stats) {
            stats.thoughts = Number(data.stats.thoughts || data.stats.total_thoughts || 0);
            stats.senses = Number(data.stats.senses || data.stats.agents_interaction || 0);
            stats.sleepEvents = Number(data.stats.sleep_events || 0);
            stats.visibleMessages = Number(data.stats.visible_messages || 0);
            stats.actions = Number(data.stats.action_events || 0);
            stats.activeNodes = Number(data.stats.active_nodes || 0);
            stats.unresolved = Number(data.stats.unresolved || data.stats.total_questions || 0);
            stats.memoryItems = Number(data.stats.memory_items || 0);
            stats.lastOutward = data.stats.last_outward || stats.lastOutward;
            stats.completionSignals = Number(data.stats.completion_signals || 0);
            stats.lastCompletionSignal = data.last_completion_signal || data.stats.last_completion_signal || '';
            stats.stopReason = data.stop_reason || data.stats.stop_reason || '';
            stats.metrics = {
                novelty: Number((data.stats.metrics && data.stats.metrics.novelty) || 0),
                uncertainty: Number((data.stats.metrics && data.stats.metrics.uncertainty) || 0),
                sleep_pressure: Number((data.stats.metrics && data.stats.metrics.sleep_pressure) || 0),
                context_load: Number((data.stats.metrics && data.stats.metrics.context_load) || 0)
            };
            stats.selfState = normalizeSelfState(data.stats.self_state || stats.selfState);
            stats.needs = normalizeNeeds(data.stats.needs || stats.needs);
            stats.survivability = normalizeSurvivability(data.stats.survivability || stats.survivability);
            stats.persistentMemory = normalizePersistentMemory(data.stats.persistent_memory || stats.persistentMemory);
            stats.environment = normalizeEnvironment(data.stats.environment || stats.environment);
            stats.phase = data.phase || data.stats.current_phase || 'idle';
        }

        updateButtons();
        updateContextInputState();
        requestStatsFlush();

        if (!isRunning && stats.iteration > 0) {
            document.getElementById('systemStatus').textContent = 'Завершено';
            document.getElementById('infoStatus').textContent = 'Завершено';
        }
    } catch (error) {
        console.error('Status load failed', error);
    }
}

async function loadHistory() {
    try {
        const response = await fetch(`${API_BASE_URL}/api/task/history`);
        const data = await response.json();
        const history = Array.isArray(data.history) ? data.history : [];

        if (!history.length) {
            return;
        }

        // Clear existing stream and rebuild from history
        const stream = document.getElementById('output');
        if (stream) stream.innerHTML = '';
        renderedEventKeys.clear();
        eventBuffer.length = 0;
        filterCounts.all = 0;
        filterCounts.thought = 0;
        filterCounts.sense = 0;
        filterCounts.action = 0;
        filterCounts.sleep = 0;
        filterCounts.user = 0;
        filterCounts.external = 0;

        history.forEach((entry) => {
            addEventCard({
                iteration: entry.iteration,
                agent: entry.agent,
                output: entry.raw_output,
                parsed: entry.parsed || {}
            });
        });
    } catch (error) {
        console.error('History load failed', error);
    }
}

function updateContextInputState() {
    const contextInput = document.getElementById('contextInput');
    const injectBtn = document.getElementById('injectBtn');

    contextInput.disabled = !isRunning;
    injectBtn.disabled = !isRunning;
}

async function injectContext() {
    const contextInput = document.getElementById('contextInput');
    const information = contextInput.value.trim();

    if (!information) {
        alert('Введіть інформацію для внесення.');
        return;
    }

    if (!isRunning) {
        alert('Система не запущена.');
        return;
    }

    try {
        const response = await fetch(`${API_BASE_URL}/api/task/inject-context`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ information })
        });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || 'Не вдалося додати контекст');
        }

        if (data.success) {
            addLocalUserCard(information);
            contextInput.value = '';
        }
    } catch (error) {
        alert(`Помилка внесення: ${error.message}`);
    }
}

function buildUserCard(information) {
    const card = document.createElement('article');
    card.className = 'event-card user';
    card.setAttribute('data-kind', 'user');

    card.innerHTML = `
        <div class="event-header">
            <div class="event-title-wrap">
                <div class="event-title">Користувацький сигнал</div>
                <div class="event-chip">queued</div>
            </div>
            <div class="event-counter">Черга</div>
        </div>
        <div class="event-body">${escapeHtml(information)}</div>
        <div class="event-meta">
            <div class="meta-box"><strong>Причина</strong>Цей фрагмент буде поданий у наступний когнітивний такт.</div>
            <div class="meta-box"><strong>Зовнішній меседж</strong>немає</div>
            <div class="meta-box"><strong>Активні вузли</strong>оновляться після обробки</div>
            <div class="meta-box"><strong>Невирішене</strong>може змінитися на наступному такті</div>
        </div>
    `;

    return card;
}

function addLocalUserCard(information) {
    const card = buildUserCard(information);
    eventBuffer.push({ kind: 'user', info: information });
    capBuffer();

    applyFilterHidden(card);
    appendToStream(card);

    // Incremental filter badge counting
    filterCounts.all += 1;
    if (filterCounts['user'] !== undefined) filterCounts['user'] += 1;
    updateFilterBadgeDOM();
}

function filterMessages(filter) {
    currentFilter = filter;

    document.querySelectorAll('.filter-tab').forEach((tab) => {
        tab.classList.toggle('active', tab.getAttribute('data-filter') === filter);
    });

    document.querySelectorAll('.event-card').forEach((card) => {
        card.classList.toggle('hidden', !cardMatchesFilter(card, filter));
    });
}

function updateButtons() {
    document.getElementById('startBtn').disabled = isRunning && !isPaused;
    document.getElementById('startBtn').textContent = isPaused ? '▶️ Продовжити' : '▶️ Запустити цикл';
    document.getElementById('stopBtn').disabled = !isRunning;
    document.getElementById('pauseBtn').disabled = !isRunning || isPaused;
    updateContextInputState();
}

// --- rAF-batched stats display (avoids touching DOM on every event) ---
let _statsDirty = false;
let _statsRAF = null;
const _lastDisplayed = {};  // cache of last values written to DOM
const _domCache = {};       // cached getElementById references

function _dom(id) {
    if (!_domCache[id]) _domCache[id] = document.getElementById(id);
    return _domCache[id];
}

function _setText(id, value) {
    const str = String(value);
    if (_lastDisplayed[id] !== str) {
        _lastDisplayed[id] = str;
        const el = _dom(id);
        if (el) el.textContent = str;
    }
}

function _setWidth(id, value) {
    const str = String(value);
    if (_lastDisplayed[id] !== str) {
        _lastDisplayed[id] = str;
        const el = _dom(id);
        if (el) el.style.width = str;
    }
}

function _flushStatsDisplay() {
    if (!_statsDirty) return;
    _statsDirty = false;
    _statsRAF = null;

    _setText('statIteration', stats.iteration);
    _setText('statThoughts', stats.thoughts);
    _setText('statSenses', stats.senses);
    _setText('statSleep', stats.sleepEvents);
    _setText('statActions', stats.actions);
    _setText('statNodes', stats.activeNodes);
    _setText('statUnresolved', stats.unresolved);
    _setText('statMemory', stats.memoryItems);
    _setText('statVisible', stats.visibleMessages);

    const progressRatio = stats.maxIterations ? Math.min(1, stats.iteration / stats.maxIterations) : 0;
    const progressPercent = Math.round(progressRatio * 100);

    _setText('noveltyValue', stats.metrics.novelty.toFixed(2));
    _setText('uncertaintyValue', stats.metrics.uncertainty.toFixed(2));
    _setText('sleepPressureValue', stats.metrics.sleep_pressure.toFixed(2));
    _setText('progressValue', `${progressPercent}%`);

    _setWidth('noveltyBar', `${stats.metrics.novelty * 100}%`);
    _setWidth('uncertaintyBar', `${stats.metrics.uncertainty * 100}%`);
    _setWidth('sleepPressureBar', `${stats.metrics.sleep_pressure * 100}%`);
    _setWidth('progressBar', `${progressPercent}%`);
    _setWidth('sideProgressBar', `${progressPercent}%`);

    _setText('progressText', `${stats.iteration} / ${stats.maxIterations}`);
    _setText('iterationDisplay', `Такт ${stats.iteration} / ${stats.maxIterations}`);
    _setText('phaseStatus', stats.phase);
    _setText('infoPhase', stats.phase);
    _setText('infoMode', stats.selfState.current_mode);
    _setText('environmentModeValue', stats.environment.mode);
    _setText('infoNeed', stats.selfState.dominant_need);
    _setText('infoActionCount', String(stats.actions));
    _setText('identityValue', stats.selfState.identity);
    _setText('tensionValue', Number(stats.selfState.tension || 0).toFixed(2));
    _setText('failurePatternValue', stats.selfState.recent_failure_pattern || 'none');
    _setText('commitmentBox', stats.selfState.commitment || 'Система ще не сформувала commitment.');
    _setText('survivabilityStatus', stats.survivability.status);
    _setText('survivabilityRisk', Number(stats.survivability.risk || 0).toFixed(2));
    _setText('survivabilityStalled', String(stats.survivability.stalled_ticks || 0));
    _setText('survivabilitySuccessTick', String(stats.survivability.last_success_tick || 0));
    _setText('survivabilityInterventionBox', stats.survivability.intervention && stats.survivability.intervention !== 'none'
        ? `${stats.survivability.intervention}. ${stats.survivability.notes || ''}`.trim()
        : (stats.survivability.notes || 'Система поки працює стабільно.'));
    _setText('persistentMemoryAvailable', stats.persistentMemory.stats.available ? 'on' : 'off');
    _setText('persistentMemoryCount', String(stats.persistentMemory.stats.total_records || 0));
    _setText('persistentMemoryStored', String(stats.persistentMemory.stats.last_stored || 0));
    _setText('persistentMemoryArchived', String(stats.persistentMemory.stats.last_archived || 0));
    _setText('persistentRecallBox', stats.persistentMemory.recall || 'Постійний recall ще не зібрано.');
    _setText('persistentSleepBox', stats.persistentMemory.sleep_summary || 'Sleep-консолідація Aura ще не запускалась.');
    _setText('environmentResultBox', stats.environment.last_result || 'Світ ще не повертав результат дії.');

    updateNeedDisplay();

    const outwardCopy = stats.lastOutward || 'немає';
    _setText('lastOutwardPreview', truncateText(outwardCopy, 80));
    _setText('lastOutwardBox', stats.stopReason || stats.lastCompletionSignal || stats.lastOutward || 'Система ще не винесла жодної думки назовні.');
}

function requestStatsFlush() {
    _statsDirty = true;
    if (!_statsRAF) {
        _statsRAF = requestAnimationFrame(_flushStatsDisplay);
    }
}

function updateNeedDisplay() {
    const needKeys = ['coherence', 'novelty', 'agency', 'continuity', 'orientation', 'relation', 'integration'];

    needKeys.forEach((key) => {
        const normalizedKey = key.charAt(0).toUpperCase() + key.slice(1);
        const value = Number(stats.needs[key] || 0);
        document.getElementById(`need${normalizedKey}Value`).textContent = value.toFixed(2);
        document.getElementById(`need${normalizedKey}Bar`).style.width = `${value * 100}%`;
    });
}

function normalizeSelfState(selfState) {
    return {
        identity: selfState.identity || 'continuous cognitive stream',
        current_mode: selfState.current_mode || 'exploration',
        dominant_need: selfState.dominant_need || 'orientation',
        tension: Number(selfState.tension || 0),
        commitment: selfState.commitment || '',
        recent_failure_pattern: selfState.recent_failure_pattern || 'none'
    };
}

function normalizeNeeds(needs) {
    return {
        coherence: Number(needs.coherence || 0),
        novelty: Number(needs.novelty || 0),
        agency: Number(needs.agency || 0),
        continuity: Number(needs.continuity || 0),
        orientation: Number(needs.orientation || 0),
        relation: Number(needs.relation || 0),
        integration: Number(needs.integration || 0)
    };
}

function normalizeSurvivability(survivability) {
    return {
        status: survivability.status || 'stable',
        risk: Number(survivability.risk || 0),
        dominant_need: survivability.dominant_need || 'orientation',
        dominant_need_delta: Number(survivability.dominant_need_delta || 0),
        stalled_ticks: Number(survivability.stalled_ticks || 0),
        last_success_tick: Number(survivability.last_success_tick || 0),
        intervention: survivability.intervention || 'none',
        notes: survivability.notes || 'system is stable'
    };
}

function normalizePersistentMemory(persistentMemory) {
    const stats = persistentMemory.stats || {};
    return {
        recall: persistentMemory.recall || '',
        sleep_summary: persistentMemory.sleep_summary || '',
        stats: {
            available: Boolean(stats.available),
            total_records: Number(stats.total_records || 0),
            last_stored: Number(stats.last_stored || 0),
            last_archived: Number(stats.last_archived || 0)
        }
    };
}

function normalizeEnvironment(environment) {
    return {
        mode: environment.mode || 'act',
        affordances: Array.isArray(environment.affordances) ? environment.affordances : [],
        last_result: environment.last_result || '',
        wsl_distro: environment.wsl_distro || '',
        wsl_user: environment.wsl_user || '',
        wsl_cwd: environment.wsl_cwd || '',
        last_command: environment.last_command || ''
    };
}

function clearOutput() {
    const output = document.getElementById('output');
    renderedEventKeys.clear();
    eventBuffer.length = 0;
    filterCounts.all = 0;
    filterCounts.thought = 0;
    filterCounts.sense = 0;
    filterCounts.action = 0;
    filterCounts.sleep = 0;
    filterCounts.user = 0;
    filterCounts.external = 0;
    output.innerHTML = `
        <div class="empty-state">
            <div>
                <div class="empty-state-icon">🧠</div>
                <div>Після запуску тут з’являться когнітивні такти, сенсорні знімки й фази сну.</div>
            </div>
        </div>
    `;

    currentFilter = 'all';
    document.querySelectorAll('.filter-tab').forEach((tab) => {
        tab.classList.toggle('active', tab.getAttribute('data-filter') === 'all');
    });

    stats = {
        iteration: 0,
        maxIterations: parseInt(document.getElementById('maxIterations').value, 10),
        thoughts: 0,
        senses: 0,
        sleepEvents: 0,
        actions: 0,
        visibleMessages: 0,
        activeNodes: 0,
        unresolved: 0,
        memoryItems: 0,
        phase: 'idle',
        lastOutward: '',
        stopReason: '',
        lastCompletionSignal: '',
        completionSignals: 0,
        selfState: {
            identity: 'continuous cognitive stream',
            current_mode: 'exploration',
            dominant_need: 'orientation',
            tension: 0,
            commitment: '',
            recent_failure_pattern: 'none'
        },
        survivability: {
            status: 'stable',
            risk: 0,
            dominant_need: 'orientation',
            dominant_need_delta: 0,
            stalled_ticks: 0,
            last_success_tick: 0,
            intervention: 'none',
            notes: 'system is stable'
        },
        persistentMemory: {
            recall: '',
            sleep_summary: '',
            stats: {
                available: false,
                total_records: 0,
                last_stored: 0,
                last_archived: 0
            }
        },
        environment: {
            mode: document.getElementById('environmentMode').value || 'act',
            affordances: [],
            last_result: '',
            wsl_distro: '',
            wsl_user: '',
            wsl_cwd: '',
            last_command: ''
        },
        needs: {
            coherence: 0,
            novelty: 0,
            agency: 0,
            continuity: 0,
            orientation: 0,
            relation: 0,
            integration: 0
        },
        metrics: {
            novelty: 0,
            uncertainty: 0,
            sleep_pressure: 0,
            context_load: 0
        }
    };

    document.getElementById('systemStatus').textContent = 'Готово';
    document.getElementById('infoStatus').textContent = 'Готово';
    document.getElementById('systemMode').textContent = 'Standby';
    updateFilterBadges();
    _flushStatsDisplay();
}

function updateFilterBadgeDOM() {
    document.getElementById('badgeAll').textContent = filterCounts.all;
    document.getElementById('badgeThought').textContent = filterCounts.thought;
    document.getElementById('badgeSense').textContent = filterCounts.sense;
    document.getElementById('badgeAction').textContent = filterCounts.action;
    document.getElementById('badgeSleep').textContent = filterCounts.sleep;
    document.getElementById('badgeUser').textContent = filterCounts.user;
    const badgeExternal = document.getElementById('badgeExternal');
    if (badgeExternal) badgeExternal.textContent = filterCounts.external;
}

function updateFilterBadges() {
    // DEPRECATED: kept for backward compat; use updateFilterBadgeDOM for O(1)
    filterCounts.all = 0;
    filterCounts.thought = 0;
    filterCounts.sense = 0;
    filterCounts.action = 0;
    filterCounts.sleep = 0;
    filterCounts.user = 0;
    filterCounts.external = 0;
    document.querySelectorAll('.event-card').forEach((card) => {
        const kind = card.getAttribute('data-kind');
        filterCounts.all += 1;
        if (filterCounts[kind] !== undefined) filterCounts[kind] += 1;
        if (card.getAttribute('data-external') === '1') filterCounts.external += 1;
    });
    updateFilterBadgeDOM();
}

function buildEventKey(data) {
    const parsed = data.parsed || {};
    return [
        data.iteration,
        inferEventKind(data),
        data.agent || '',
        parsed.sleep_stage || '',
        parsed.thought_type || '',
        parsed.action_stage || '',
        parsed.action_target || '',
        parsed.action_status || '',
        parsed.reason || '',
        (parsed.thought || data.output || '').slice(0, 120)
    ].join('|');
}

const HTML_ESCAPE_MAP = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const HTML_ESCAPE_RE = /[&<>"']/g;
function escapeHtml(text) {
    if (typeof text !== 'string') return '';
    return text.replace(HTML_ESCAPE_RE, (ch) => HTML_ESCAPE_MAP[ch]);
}

function truncateText(text, length) {
    if (text.length <= length) {
        return text;
    }
    return `${text.slice(0, length - 1)}…`;
}

document.getElementById('temperature').addEventListener('input', (event) => {
    document.getElementById('tempValue').textContent = event.target.value;
});

document.addEventListener('DOMContentLoaded', async () => {
    connectWebSocket();
    // Initialize verbose meta toggle from localStorage
    try {
        const chk = document.getElementById('toggleVerboseMeta');
        if (chk) {
            chk.checked = localStorage.getItem('showVerboseMeta') === 'true';
            chk.addEventListener('change', (e) => {
                try { localStorage.setItem('showVerboseMeta', e.target.checked ? 'true' : 'false'); } catch(_) {}
                renderStream(); // re-render so the toggle applies to existing cards too
            });
        }
    } catch (e) {
        // ignore
    }

    // Initialize stream window ("last N") selector from localStorage
    try {
        const winSel = document.getElementById('windowSelect');
        if (winSel) {
            const saved = (function(){ try { return localStorage.getItem('streamWindow'); } catch(_) { return null; } })();
            if (saved) winSel.value = saved;
            visibleWindow = (winSel.value === 'all') ? Infinity : (parseInt(winSel.value, 10) || 20);
            winSel.addEventListener('change', (e) => setVisibleWindow(e.target.value));
        }
    } catch (e) {
        // ignore
    }

    await loadStatus();
    await loadHistory();
    setInterval(loadStatus, 5000);
});
