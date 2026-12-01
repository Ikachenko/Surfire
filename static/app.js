
const API = "/api";

const pageTitles = {
    dashboard: "System Dashboard",
    network: "Network Overview",
    incidents: "Past Incidents",
    logs: "System Logs"
};


// --------------------------------------------------
// GENERAL HELPERS
// --------------------------------------------------

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}

function formatRuntime(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;

    return [h, m, s]
        .map(value => String(value).padStart(2, "0"))
        .join(":");
}

function formatDate(value) {
    if (!value) return "—";

    return new Date(value).toLocaleString();
}

function confidence(value) {
    if (value === null || value === undefined) return "—";
    return `${(value * 100).toFixed(1)}%`;
}

// --------------------------------------------------
// OPERATOR POPUPS
// --------------------------------------------------

const shownRiskPopups = new Set();
const shownFollowupPopups = new Set();

let activePopupIncident = null;

function createPopupContainer() {
    if (document.getElementById("operator-popup")) return;

    const style = document.createElement("style");

    style.textContent = `
        .operator-popup-overlay {
            position: fixed;
            inset: 0;
            background: rgba(0, 0, 0, 0.7);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 9999;
            padding: 20px;
        }

        .operator-popup {
            width: 100%;
            max-width: 460px;
            background: var(--card, #1c1c1c);
            border: 1px solid var(--border, #444);
            border-radius: 12px;
            padding: 26px;
            color: var(--text, white);
        }

        .operator-popup h2 {
            margin-top: 0;
        }

        .operator-popup p {
            line-height: 1.6;
            color: var(--muted, #aaa);
        }

        .operator-popup-actions {
            display: flex;
            gap: 10px;
            margin-top: 24px;
            flex-wrap: wrap;
        }

        .operator-popup button {
            flex: 1;
            min-width: 120px;
            padding: 12px;
            border: none;
            border-radius: 7px;
            cursor: pointer;
            font-weight: bold;
        }

        .popup-confirm {
            background: #b83b35;
            color: white;
        }

        .popup-secondary {
            background: #444;
            color: white;
        }

        .operator-popup button:disabled {
            opacity: 0.5;
            cursor: not-allowed;
        }

        .operator-popup {
            width: 100%;
            max-width: 700px;
            max-height: 90vh;
            overflow-y: auto;
            background: var(--card, #1c1c1c);
            border: 1px solid var(--border, #444);
            border-radius: 12px;
            padding: 26px;
            color: var(--text, white);
        }

        .popup-camera {
            width: 100%;
            aspect-ratio: 16 / 9;
            background: #000;
            border-radius: 8px;
            overflow: hidden;
            margin: 18px 0;
        }

        .popup-camera img {
            width: 100%;
            height: 100%;
            object-fit: contain;
        }
    `;

    document.head.appendChild(style);

    const overlay = document.createElement("div");
    overlay.id = "operator-popup";
    overlay.className = "operator-popup-overlay";
    overlay.style.display = "none";

    document.body.appendChild(overlay);
}

function showOperatorPopup(title, message, buttons, showCamera = false) {
    createPopupContainer();

    const overlay = document.getElementById("operator-popup");

    overlay.innerHTML = `
        <div class="operator-popup">
            <h2>${escapeHTML(title)}</h2>
            <p>${escapeHTML(message)}</p>

            ${showCamera ? `
                <div class="popup-camera">
                    <img
                        src="/video_feed"
                        alt="Live Node 01 camera feed"
                    >
                </div>
                <p>LIVE CAMERA · NODE 01</p>
            ` : ""}

            <div class="operator-popup-actions">
                ${buttons.map((button, index) => `
                    <button
                        class="${button.primary ? "popup-confirm" : "popup-secondary"}"
                        data-popup-action="${index}"
                    >
                        ${escapeHTML(button.label)}
                    </button>
                `).join("")}
            </div>
        </div>
    `;

    overlay.style.display = "flex";

    overlay.querySelectorAll("[data-popup-action]").forEach(button => {
        button.addEventListener("click", async () => {
            const index = Number(button.dataset.popupAction);
            const action = buttons[index];

            if (action.onClick) {
                await action.onClick(button);
            }
        });
    });
}

function closeOperatorPopup() {
    const overlay = document.getElementById("operator-popup");

    if (overlay) {
        overlay.style.display = "none";
        overlay.innerHTML = "";
    }

    activePopupIncident = null;
}


// --------------------------------------------------
// NAVIGATION
// --------------------------------------------------

function switchPage(pageName) {
    document.querySelectorAll(".page").forEach(page => {
        page.classList.remove("active");
    });

    document.querySelectorAll(".nav-item").forEach(button => {
        button.classList.remove("active");
    });

    const page = document.getElementById(`page-${pageName}`);
    const button = document.querySelector(
        `.nav-item[data-page="${pageName}"]`
    );

    if (page) page.classList.add("active");
    if (button) button.classList.add("active");

    document.getElementById("page-title").textContent =
        pageTitles[pageName];

    document.getElementById("current-section").textContent =
        pageName.replace("-", " ").toUpperCase();
}

document.querySelectorAll(".nav-item").forEach(button => {
    button.addEventListener("click", () => {
        switchPage(button.dataset.page);
    });
});


// --------------------------------------------------
// SUMMARY STATISTICS
// --------------------------------------------------

function renderSummary(summary) {
    document.getElementById("active-nodes").textContent =
        summary.active_nodes;

    document.getElementById("active-incidents").textContent =
        summary.active_incidents;

    document.getElementById("total-nodes").textContent =
        summary.total_nodes;

    document.getElementById("resolved-incidents").textContent =
        summary.resolved_incidents;

    document.getElementById("runtime").textContent =
        formatRuntime(summary.runtime);
}


// --------------------------------------------------
// NODE CARDS
// --------------------------------------------------

let cameraStreamElement = null;

function renderNodes(nodes) {
    const container = document.getElementById("node-grid");

    container.innerHTML = nodes.map(node => {
        const online = node.status === "online";

        const status = online
            ? (node.demo ? "ONLINE · DEMO" : "ONLINE")
            : "PLACEHOLDER";

        const hasDetection = node.detection === "warning";

        let detectionLabel = "STANDBY";
        let detectionDetail = "No active detection";
        let detectionClass = "detection-standby";

        if (hasDetection) {
            if (node.detection_class === "fire-smoke") {
                detectionLabel = "POTENTIAL";
                detectionDetail = "Smoke classification";
                detectionClass = "detection-smoke";

            } else if (node.detection_class === "fire") {
                detectionLabel = "RISK";
                detectionDetail = "Fire classification";
                detectionClass = "detection-fire";

            } else {
                detectionLabel = "WARNING";
                detectionDetail = "Unclassified detection";
                detectionClass = "detection-warning";
            }
        }

        const cameraMessage = !online
            ? "Camera not installed"
            : node.camera_status === "demo"
                ? "Camera integration pending"
                : node.camera_status === "online"
                    ? "Camera connected"
                    : "Camera unavailable";

        const gasValue = node.gas_raw !== null
            ? escapeHTML(node.gas_raw)
            : "Awaiting telemetry";

        const confidenceValue =
            hasDetection && node.confidence !== null
                ? Math.max(0, Math.min(1, node.confidence))
                : null;

        const confidenceText = confidenceValue !== null
            ? confidence(confidenceValue)
            : "—";

        const confidenceWidth = confidenceValue !== null
            ? `${confidenceValue * 100}%`
            : "0%";

        return `
            <article class="node-card ${online ? "online" : "placeholder"}">

                <div class="node-header">
                    <h4>${escapeHTML(node.name)}</h4>
                    <span class="node-status ${online ? "online" : "placeholder"}">
                        ${status}
                    </span>
                </div>

                <div class="node-location">
                    ${escapeHTML(node.sector)} · ${escapeHTML(node.location)}
                </div>

                <div class="camera-box">
                    <span class="camera-label">
                        ${online ? "CAMERA 01 · LIVE" : "NO CAMERA"}
                    </span>

                    ${node.id === "node-01" &&
                    online &&
                    node.camera_status === "online"
                        ? `<div id="node01-camera-slot"></div>`
                        : `
                            <div class="camera-icon">▣</div>
                            <span>${escapeHTML(cameraMessage)}</span>
                        `
                    }
                </div>

                <div class="node-metrics">

                    <div class="metric detection-metric ${detectionClass}">
                        <div class="metric-label">YOLO DETECTION</div>

                        <div class="metric-value">
                            ${detectionLabel}
                        </div>

                        <div class="metric-subtitle">
                            ${escapeHTML(detectionDetail)}
                        </div>

                        <div class="confidence-row">
                            <span>CONFIDENCE</span>
                            <strong>${confidenceText}</strong>
                        </div>

                        <div class="confidence-track">
                            <div
                                class="confidence-fill"
                                style="width: ${confidenceWidth}"
                            ></div>
                        </div>
                    </div>

                    <div class="metric">
                        <div class="metric-label">MQ-2 READING</div>
                        <div class="metric-value">${gasValue}</div>
                        <div class="metric-subtitle">
                            Raw ADC value
                        </div>
                    </div>

                </div>
            </article>
        `;
    }).join("");

    const cameraSlot = document.getElementById("node01-camera-slot");

    if (cameraSlot) {
        if (!cameraStreamElement) {
            cameraStreamElement = document.createElement("img");
            cameraStreamElement.src = "/video_feed";
            cameraStreamElement.alt = "Node 01 live camera feed";
            cameraStreamElement.className = "camera-stream";
        }

        cameraSlot.appendChild(cameraStreamElement);
    } else if (cameraStreamElement) {
        cameraStreamElement.remove();
        cameraStreamElement = null;
    }
}

// --------------------------------------------------
// NETWORK OVERVIEW
// --------------------------------------------------

function renderNetwork(nodes) {
    const container = document.getElementById("network-table");

    container.innerHTML = nodes.map(node => {
        const online = node.status === "online";

        return `
            <tr>
                <td><strong>${escapeHTML(node.name)}</strong></td>
                <td>${escapeHTML(node.sector)}</td>
                <td>${escapeHTML(node.location)}</td>

                <td>
                    <span class="table-status ${online ? "" : "planned"}">
                        ${online ? (node.demo ? "ONLINE · DEMO" : "ONLINE") : "PLANNED"}
                    </span>
                </td>

                <td>
                    ${escapeHTML(node.camera_status.toUpperCase())}
                </td>

                <td>
                    ${node.gas_raw === null
                        ? "—"
                        : escapeHTML(node.gas_raw)}
                </td>
            </tr>
        `;
    }).join("");
}


// --------------------------------------------------
// INCIDENT HISTORY
// --------------------------------------------------

function renderIncidents(incidents) {
    const container = document.getElementById("incident-table");

    if (incidents.length === 0) {
        container.innerHTML = `
            <tr>
                <td colspan="7" class="empty-row">
                    No incidents recorded.
                </td>
            </tr>
        `;
        return;
    }

    container.innerHTML = incidents.map(incident => {
        const status = (incident.status || "unknown").toLowerCase();

        const statusLabels = {
            potential: "POTENTIAL",
            risk: "RISK",
            confirmed: "CONFIRMED",
            resolved: "RESOLVED",
            false_alarm: "FALSE ALARM"
        };

        const label = statusLabels[status] || status.toUpperCase();

        return `
            <tr>
                <td>${formatDate(incident.time)}</td>
                <td>${escapeHTML(incident.node_name)}</td>
                <td>${escapeHTML(incident.sector)}</td>
                <td>${escapeHTML(incident.detection_class || "Unknown")}</td>
                <td>${confidence(incident.confidence)}</td>
                <td>${incident.gas_raw ?? "—"}</td>
                <td>
                    <span class="table-status ${status === "resolved" ? "planned" : ""}">
                        ${escapeHTML(label)}
                    </span>
                </td>
            </tr>
        `;
    }).join("");
}

// --------------------------------------------------
// INCIDENT WORKFLOW
// --------------------------------------------------

function handleIncidentPopups(incidents) {
    for (const incident of incidents) {
        const id = String(incident.id);
        const status = (incident.status || "").toLowerCase();

        // A fire classification requires operator verification.
        if (
            status === "risk" &&
            !shownRiskPopups.has(id) &&
            activePopupIncident === null
        ) {
            shownRiskPopups.add(id);
            activePopupIncident = id;

            showOperatorPopup(
                "FIRE RISK DETECTED",
                `Node ${incident.node_name} has detected a possible fire. Please verify the situation before confirming this incident.`,
                [
                    {
                        label: "Confirm fire",
                        primary: true,
                        onClick: button => confirmIncident(incident.id, button)
                    },
                    {
                        label: "False alarm",
                        primary: false,
                        onClick: button => markFalseAlarm(incident.id, button)
                    }
                ],
                true
            );

            return;
        }

        // Confirmed incidents require an operator resolution decision.
        if (
            status === "confirmed" &&
            !shownFollowupPopups.has(id) &&
            activePopupIncident === null
        ) {
            shownFollowupPopups.add(id);
            activePopupIncident = id;

            showOperatorPopup(
                "INCIDENT FOLLOW-UP",
                `Has the incident at ${incident.node_name} been resolved?`,
                [
                    {
                        label: "Yes, resolved",
                        primary: true,
                        onClick: button => resolveIncident(incident.id, button)
                    },
                    {
                        label: "No, still ongoing",
                        onClick: () => {
                            closeOperatorPopup();

                            showOperatorPopup(
                                "INCIDENT STILL ONGOING",
                                "Keep the incident open. Contact the appropriate emergency services if assistance is needed.",
                                [
                                    {
                                        label: "Understood",
                                        onClick: () => closeOperatorPopup()
                                    }
                                ]
                            );
                        }
                    }
                ]
            );

            return;
        }
    }
}

async function confirmIncident(incidentId, button) {
    button.disabled = true;
    button.textContent = "Confirming...";

    try {
        const response = await fetch(
            `${API}/incidents/${incidentId}/confirm`,
            { method: "POST" }
        );

        if (!response.ok) {
            throw new Error("Could not confirm incident");
        }

        closeOperatorPopup();
        await loadDashboard();

    } catch (error) {
        console.error(error);
        button.disabled = false;
        button.textContent = "Retry";
    }
}

async function markFalseAlarm(incidentId, button) {
    button.disabled = true;
    button.textContent = "Updating...";

    try {
        const response = await fetch(
            `${API}/incidents/${incidentId}/false-alarm`,
            { method: "POST" }
        );

        if (!response.ok) {
            throw new Error("Could not mark incident as false alarm");
        }

        closeOperatorPopup();
        await loadDashboard();

    } catch (error) {
        console.error(error);
        button.disabled = false;
        button.textContent = "Retry";
    }
}

async function resolveIncident(incidentId, button) {
    button.disabled = true;
    button.textContent = "Updating...";

    try {
        const response = await fetch(
            `${API}/incidents/${incidentId}/resolve`,
            { method: "POST" }
        );

        if (!response.ok) {
            throw new Error("Could not resolve incident");
        }

        closeOperatorPopup();
        await loadDashboard();

    } catch (error) {
        console.error(error);
        button.disabled = false;
        button.textContent = "Retry";
    }
}

// --------------------------------------------------
// SYSTEM LOGS
// --------------------------------------------------

function renderLogs(logs) {
    const container = document.getElementById("logs-list");

    container.className = "logs-list";

    if (logs.length === 0) {
        container.innerHTML = `
            <div class="empty-row">No system logs available.</div>
        `;
        return;
    }

    container.innerHTML = logs.map(log => `
        <div class="log-entry">
            <div class="log-time">${formatDate(log.time)}</div>
            <div class="log-level ${escapeHTML(log.level)}">
                ${escapeHTML(log.level)}
            </div>
            <div class="log-message">
                ${escapeHTML(log.message)}
                ${log.node_id
                    ? `<span style="color:var(--muted)">
                        · ${escapeHTML(log.node_id)}
                       </span>`
                    : ""}
            </div>
        </div>
    `).join("");
}


// --------------------------------------------------
// INCIDENT RESOLUTION
// --------------------------------------------------

document.addEventListener("click", async event => {
    const button = event.target.closest("[data-resolve]");

    if (!button) return;

    const incidentId = button.dataset.resolve;

    button.disabled = true;
    button.textContent = "Updating...";

    try {
        const response = await fetch(
            `${API}/incidents/${incidentId}/resolve`,
            { method: "POST" }
        );

        if (!response.ok) {
            throw new Error("Could not resolve incident");
        }

        await loadDashboard();

    } catch (error) {
        console.error(error);
        button.disabled = false;
        button.textContent = "Retry";
    }
});


// --------------------------------------------------
// SERVER CONNECTION AND DATA UPDATES
// --------------------------------------------------

async function loadDashboard() {
    try {
        const response = await fetch(`${API}/state`, {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("Server returned an error");
        }

        const data = await response.json();

        renderSummary(data.summary);
        renderNodes(data.nodes);
        renderNetwork(data.nodes);
        renderIncidents(data.incidents);
        renderLogs(data.logs);

        handleIncidentPopups(data.incidents);

        document.getElementById("server-status").textContent =
            "SERVER ONLINE";

        document.querySelector(
            ".connection-indicator .status-dot"
        ).className = "status-dot green";

    } catch (error) {
        console.error("Dashboard update failed:", error);

        document.getElementById("server-status").textContent =
            "SERVER OFFLINE";

        document.querySelector(
            ".connection-indicator .status-dot"
        ).className = "status-dot red-dot";
    }
}


// --------------------------------------------------
// CLOCK
// --------------------------------------------------

function updateClock() {
    document.getElementById("clock").textContent =
        new Date().toLocaleTimeString();
}


// --------------------------------------------------
// INITIALIZE
// --------------------------------------------------

updateClock();
loadDashboard();

setInterval(updateClock, 1000);
setInterval(loadDashboard, 1000);
