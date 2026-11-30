const API_BASE = "";

const categories = {
    breakdown: "Поломка",
    changeover: "Переналадка",
    waiting_for_materials: "Ожидание сырья",
    other: "Другое"
};

const stopCountRules = new Intl.PluralRules("ru-RU");
const stopCountWords = { one: "остановка", few: "остановки", many: "остановок" };
const warningTranslations = {
    "Cycle production does not match quality summary": "Выпуск по циклам не совпадает с данными контроля качества.",
    "Quality summary does not cover the whole shift": "Данные контроля качества охватывают только часть смены."
};

const statusMessage = document.getElementById("statusMessage");
const loadButton = document.getElementById("loadButton");
const shiftInput = document.getElementById("shiftId");
const roleSelect = document.getElementById("roleSelect");
const adminPanel = document.getElementById("adminPanel");
const eventsContainer = document.getElementById("eventsContainer");

let currentShift = null;

function applyRole() {
    document.body.dataset.role = roleSelect.value;
    adminPanel.hidden = roleSelect.value !== "admin";
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}

function showStatus(message, isError = false) {
    statusMessage.textContent = message;
    statusMessage.className = "status-message visible";

    if (isError) {
        statusMessage.classList.add("error");
    }
}

function hideStatus() {
    statusMessage.className = "status-message";
}

function formatDate(value) {
    return new Date(value).toLocaleString("ru-RU", {
        day: "2-digit",
        month: "2-digit",
        hour: "2-digit",
        minute: "2-digit"
    });
}

function formatCategory(category) {
    return categories[category] || category || "Не определено";
}

function setText(id, value) {
    document.getElementById(id).textContent = value;
}

function translateWarning(warning) {
    const missingSignal = /^Machine signal unavailable for ([\d.]+) minutes\./.exec(warning);
    if (missingSignal) {
        const minutes = Number(missingSignal[1]).toLocaleString("ru-RU");
        return `Сигнал станка отсутствовал ${minutes} мин. Доступность и эффективность рассчитаны по неполным данным.`;
    }
    return warningTranslations[warning] || "Проверьте данные смены.";
}

function renderMetrics(data) {
    // Сервер считает OEE как произведение доступности, производительности и качества.
    // Доступность = время RUN из states / плановое время из shifts.
    // Производительность = (цикл из shifts / число гнёзд) × выпуск из quality / время RUN.
    // Качество = (выпуск − брак) / выпуск по quality. Цель смены берётся из shifts.target_good.
    // При импорте эти наборы находятся в PostgreSQL oee_imported_shifts.payload.
    const metrics = data.metrics;
    const production = data.production;

    setText("oeeValue", `${metrics.oee}%`);
    setText("availabilityValue", `${metrics.availability}%`);
    setText("performanceValue", `${metrics.performance}%`);
    setText("qualityValue", `${metrics.quality}%`);

    setText("totalProduced", production.total);
    setText("goodProduced", production.good);
    setText("rejectedProduced", production.rejected);
    setText("targetProduced", production.target_good);
}

function renderAdminData(data) {
    const sourceNames = { csv: "Демонстрационный CSV", postgresql: "PostgreSQL" };
    const {total, cycle_produced: cycleProduced} = data.production;
    // Сервер суммирует cycles.produced. Сравниваем его с итогом quality.produced.
    setText("adminDataSource", sourceNames[data.data_source] || "—");
    setText("adminCycleProduced", cycleProduced ?? "—");
    setText("adminProductionDifference", cycleProduced == null ? "—" : cycleProduced - total);
}

function renderEvents(events) {
    const count = events.length;
    setText("eventCount", `${count} ${stopCountWords[stopCountRules.select(count)]}`);

    if (!events.length) {
        eventsContainer.innerHTML =
            '<p class="empty-state">Остановки не обнаружены</p>';
        return;
    }

    eventsContainer.innerHTML = events.map((event, index) => {
        const classification = event.classification || {};
        const correction = event.supervisor_correction;
        const finalCategory = event.final_category;
        const aiCategory = classification.category;

        const evidence = [
            ...(event.messages || []),
            ...(event.notes || [])
        ];

        const evidenceHTML = evidence.length
            ? evidence.map(item => `<div>• ${escapeHTML(item)}</div>`).join("")
            : "Нет дополнительной информации";

        const optionsHTML = Object.entries(categories).map(
            ([value, label]) => `
                <option value="${value}"
                    ${value === finalCategory ? "selected" : ""}>
                    ${label}
                </option>
            `
        ).join("");

        return `
            <article class="event-card">
                <div class="event-top">
                    <div>
                        <h3>Остановка № ${index + 1}</h3>
                        <div class="event-time">
                            ${formatDate(event.start)} –
                            ${formatDate(event.end)}
                        </div>
                    </div>

                    <div class="event-duration">
                        ${event.duration_minutes} мин.
                    </div>
                </div>

                <div class="category-badge">
                    Итоговая категория: ${escapeHTML(formatCategory(finalCategory))}
                </div>

                <div class="event-evidence">
                    <div>
                        <strong>Предположение ИИ:</strong>
                        ${escapeHTML(formatCategory(aiCategory))}
                        (оценка модели ${Math.round((classification.confidence || 0) * 100)}%)
                    </div>

                    <div>
                        <strong>Причина:</strong>
                        ${escapeHTML(classification.explanation || "Не указана")}
                    </div>

                    <div>
                        <strong>Доказательства:</strong>
                        ${evidenceHTML}
                    </div>

                    ${classification.requires_review
                        ? '<div class="review-warning">Требуется проверка оператора</div>'
                        : ''
                    }

                    ${correction
                        ? `<div class="correction-info">
                            <strong>Исправление оператора:</strong>
                            ${escapeHTML(formatCategory(correction.corrected_category))}
                            <br>
                            ${escapeHTML(correction.comment || "Без комментария")}
                           </div>`
                        : ''
                    }
                </div>

                <div class="correction-form">
                    <label for="category-${index}">Категория оператора</label>

                    <select id="category-${index}" class="category-select">
                        ${optionsHTML}
                    </select>

                    <input
                        type="text"
                        class="correction-comment"
                        placeholder="Комментарий оператора..."
                        value="${escapeHTML(correction?.comment || "")}"
                    >

                    <button
                        class="correction-button"
                        data-correct="${index}"
                    >
                        Сохранить решение
                    </button>
                </div>

                <div class="correction-feedback" aria-live="polite"></div>
            </article>
        `;
    }).join("");
}

function renderCauses(causes) {
    // Сервер складывает длительности STOP из states по итоговой категории каждой остановки.
    // Она берётся из SQLite corrections, если мастер сохранил решение, иначе из прогноза модели.
    const container = document.getElementById("causesContainer");

    const entries = Object.entries(causes || {});

    if (!entries.length) {
        container.innerHTML = '<p class="empty-state">Нет данных</p>';
        return;
    }

    container.innerHTML = entries.map(([category, minutes]) => `
        <div class="cause-row">
            <span>${escapeHTML(formatCategory(category))}</span>
            <strong>${minutes} мин.</strong>
        </div>
    `).join("");
}

function renderShiftInfo(data) {
    // Покрытие данными — доля наблюдаемых RUN и STOP в плановом времени смены.
    // Потеря сигнала — сумма интервалов NO_SIGNAL из states.
    const container = document.getElementById("shiftInfo");

    const rows = [
        ["Станок", data.machine_id],
        ["Смена", data.shift_id],
        ["Продукт", data.product],
        ["Начало", formatDate(data.shift_start)],
        ["Конец", formatDate(data.shift_end)],
        ["Время работы", `${Math.round(data.operating_seconds / 60)} мин.`],
        ["Плановое время", `${Math.round(data.planned_seconds / 60)} мин.`],
        ["Покрытие данными", `${data.data_coverage?.coverage_percent ?? "—"}%`],
        ["Потеря сигнала", `${Math.round((data.data_coverage?.missing_signal_seconds ?? 0) / 60)} мин.`],
        ...(data.warnings || []).map(warning => ["Предупреждение", translateWarning(warning)])
    ];

    container.innerHTML = rows.map(([label, value]) => `
        <div class="info-row">
            <span>${escapeHTML(label)}</span>
            <strong>${escapeHTML(value)}</strong>
        </div>
    `).join("");
}

function renderPerformanceChart(metrics) {
    const container = document.getElementById("performanceChart");

    const items = [
        { label: "ОЭО", key: "oee", color: "#38bdf8" },
        { label: "Доступность", key: "availability", color: "#34d399" },
        { label: "Производительность", key: "performance", color: "#a78bfa" },
        { label: "Качество", key: "quality", color: "#fbbf24" }
    ];

    container.innerHTML = items.map(item => {
        const value = Number(metrics[item.key] ?? 0);
        const safeValue = Number.isFinite(value) ? value : 0;
        const width = Math.max(0, Math.min(safeValue, 100));

        return `
            <div class="performance-item">
                <div class="performance-label">
                    <span>${item.label}</span>
                    <strong>${safeValue.toFixed(2)}%</strong>
                </div>

                <div class="performance-track">
                    <div
                        class="performance-fill"
                        style="width: ${width}%; background: ${item.color}"
                    ></div>
                </div>
            </div>
        `;
    }).join("");
}


function renderStateChart(stateDurations) {
    // Сервер суммирует интервалы из states по состояниям. Диаграмма показывает их долю
    // в общей длительности всех полученных интервалов, включая перерыв и потерю сигнала.
    const donut = document.getElementById("stateDonut");
    const legend = document.getElementById("stateLegend");

    const states = [
        { key: "RUN", label: "Работа", color: "#34d399" },
        { key: "STOP", label: "Остановка", color: "#fb7185" },
        { key: "BREAK", label: "Перерыв", color: "#fbbf24" },
        { key: "NO_SIGNAL", label: "Нет сигнала", color: "#a78bfa" }
    ];

    const values = states.map(state => {
        const raw = Number(stateDurations[state.key] ?? 0);
        return {
            ...state,
            seconds: Number.isFinite(raw) ? Math.max(0, raw) : 0
        };
    });

    const totalSeconds = values.reduce(
        (sum, state) => sum + state.seconds,
        0
    );

    const totalMinutes = totalSeconds / 60;

    setText("stateTotal", totalMinutes.toFixed(0));

    if (totalSeconds === 0) {
        donut.style.background = "var(--surface-light)";
        legend.innerHTML = '<p class="empty-state">Нет данных</p>';
        return;
    }

    let currentPercent = 0;

    const gradient = values.map(state => {
        const start = currentPercent;
        const percentage = state.seconds / totalSeconds * 100;
        currentPercent += percentage;

        return `${state.color} ${start}% ${currentPercent}%`;
    });

    donut.style.background = `conic-gradient(${gradient.join(", ")})`;

    legend.innerHTML = values.map(state => {
        const minutes = state.seconds / 60;
        const percentage = state.seconds / totalSeconds * 100;

        return `
            <div class="legend-item">
                <div
                    class="legend-dot"
                    style="background: ${state.color}"
                ></div>
                <span>${state.label}</span>
                <strong>${minutes.toFixed(0)} мин (${percentage.toFixed(1)}%)</strong>
            </div>
        `;
    }).join("");
}


function renderDashboard(data) {
    currentShift = data;

    renderMetrics(data);
    renderPerformanceChart(data.metrics || {});
    renderStateChart(data.state_durations_seconds || {});
    renderEvents(data.downtime_events || []);
    renderCauses(data.downtime_by_cause || {});
    renderShiftInfo(data);
    renderAdminData(data);
}

async function loadAnalysis() {
    const shiftId = shiftInput.value.trim();

    if (!shiftId) {
        showStatus("Введите код смены.", true);
        return;
    }

    loadButton.disabled = true;
    showStatus("Загрузка анализа смены...");

    try {
        const response = await fetch(
            `${API_BASE}/api/shifts/${encodeURIComponent(shiftId)}/analysis`
        );

        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            const message = error.detail?.startsWith?.("Unsupported shift ID:")
                ? "Смена не найдена. Проверьте код."
                : response.status === 503
                    ? "Хранилище смен временно недоступно."
                    : "Не удалось загрузить данные смены.";
            showStatus(message, true);
            return;
        }

        const data = await response.json();

        renderDashboard(data);
        hideStatus();

    } catch {
        showStatus("Не удалось загрузить данные смены. Проверьте связь с сервером.", true);
    } finally {
        loadButton.disabled = false;
    }
}

async function saveCorrection(eventIndex) {
    if (!currentShift || roleSelect.value === "admin") return;

    const event = currentShift.downtime_events[eventIndex];
    const card = eventsContainer.children[eventIndex];

    const categorySelect = card.querySelector(".category-select");
    const commentInput = card.querySelector(".correction-comment");
    const feedback = card.querySelector(".correction-feedback");
    const button = card.querySelector(".correction-button");

    button.disabled = true;
    feedback.textContent = "Сохранение...";

    try {
        const response = await fetch(
            `${API_BASE}/api/shifts/${encodeURIComponent(currentShift.shift_id)}/corrections`,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    event_start: event.start,
                    corrected_category: categorySelect.value,
                    comment: commentInput.value.trim()
                })
            }
        );

        if (!response.ok) {
            feedback.textContent = response.status === 404
                ? "Остановка не найдена. Загрузите смену повторно."
                : "Не удалось сохранить решение оператора.";
            return;
        }

        showStatus("Исправление сохранено. Обновляем анализ...");
        await loadAnalysis();

        showStatus("Решение оператора сохранено успешно.");

    } catch {
        feedback.textContent = "Не удалось сохранить решение. Проверьте связь с сервером.";
    } finally {
        button.disabled = false;
    }
}

loadButton.addEventListener("click", loadAnalysis);
roleSelect.addEventListener("change", applyRole);

shiftInput.addEventListener("keydown", event => {
    if (event.key === "Enter") {
        loadAnalysis();
    }
});

eventsContainer.addEventListener("click", event => {
    const button = event.target.closest("[data-correct]");

    if (button) {
        saveCorrection(Number(button.dataset.correct));
    }
});

applyRole();
loadAnalysis();
