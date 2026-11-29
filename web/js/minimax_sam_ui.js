import { app } from "../../scripts/app.js";
import { onLocaleChange } from "./minimax_i18n.js";

const ROOT_SELECTOR = ".mmx-postprocess";
const SAM_SELECTOR = '[data-path="face_refine.sam_model"]';
// select -> MutationObserver, so each per-select observer can be disconnected
// when its select leaves the DOM or the last Director node is removed.
const boundSelects = new Map();
let documentObserver = null;
let stopLocaleSync = null;
let scanScheduled = false;

const TEXT = "No compatible SAM .pt model found. Put an Ultralytics SAM/SAM2 checkpoint in ComfyUI/models/sams.";

function language() {
    return "en"; // fixed; kept for call-site compatibility
}

function hasCompatibleModel(select) {
    return Array.from(select?.options || []).some((option) => String(option.value || "").trim());
}

function render(select) {
    const note = select?.parentElement?.querySelector?.('[data-capability="sam_model"]');
    if (!note) return;
    const ready = hasCompatibleModel(select);
    if (note.hidden !== ready) note.hidden = ready;
    note.classList.toggle("bad", !ready);
    const text = ready ? "" : TEXT;
    if (note.textContent !== text) note.textContent = text;
}

function bind(select) {
    if (!select || boundSelects.has(select)) {
        if (select) render(select);
        return;
    }
    boundSelects.set(select, null);

    const note = document.createElement("div");
    note.className = "mmx-post-capability mmx-post-wide";
    note.dataset.capability = "sam_model";
    select.parentElement?.appendChild(note);

    if (typeof MutationObserver === "function") {
        const observer = new MutationObserver(() => render(select));
        observer.observe(select, { childList: true, subtree: true });
        boundSelects.set(select, observer);
    }
    render(select);
}

function unbindAll() {
    for (const [select, observer] of boundSelects.entries()) {
        observer?.disconnect?.();
        boundSelects.delete(select);
    }
}

function scan() {
    // Drop observers whose select left the DOM before binding fresh ones.
    for (const [select, observer] of boundSelects.entries()) {
        if (!select.isConnected) {
            observer?.disconnect?.();
            boundSelects.delete(select);
        }
    }
    document.querySelectorAll(ROOT_SELECTOR).forEach((root) => bind(root.querySelector(SAM_SELECTOR)));
}

function scheduleScan() {
    if (scanScheduled) return;
    scanScheduled = true;
    queueMicrotask(() => {
        scanScheduled = false;
        scan();
    });
}

function ensureDocumentObserver() {
    if (documentObserver || typeof MutationObserver !== "function" || !document.body) return;
    documentObserver = new MutationObserver(scheduleScan);
    documentObserver.observe(document.body, { childList: true, subtree: true });
}

function stopDocumentObserver() {
    documentObserver?.disconnect?.();
    documentObserver = null;
}

function refreshAll() {
    scan();
    document.querySelectorAll(SAM_SELECTOR).forEach(render);
}

function stopSamUi() {
    // Symmetric teardown: everything startSamUi arms must be disarmed here so
    // removing the last Director node leaves no document observers behind.
    stopDocumentObserver();
    unbindAll();
    stopLocaleSync?.();
    stopLocaleSync = null;
}

function startSamUi() {
    ensureDocumentObserver();
    if (!stopLocaleSync) stopLocaleSync = onLocaleChange(() => queueMicrotask(refreshAll));
    scheduleScan();
}

// ComfyUI's registerExtension has no per-node removal callback, so Director
// node lifetime is tracked here to stop/start the document singleton. Legacy
// class parity mirrors minimax_timeline.js isDirectorNodeDef.
const DIRECTOR_CLASSES = new Set(["MiniMaxH3MotionDirector", "ComfyMiniMaxH3MotionDirector"]);
let trackedDirectorNodes = 0;

function directorNodeEvent(nodeType, hook, onEnter) {
    const previous = nodeType.prototype[hook];
    nodeType.prototype[hook] = function () {
        const result = previous?.apply(this, arguments);
        onEnter.call(this);
        return result;
    };
}

app.registerExtension({
    name: "MiniMaxH3.MotionDirector.SAMUI",
    setup() {
        startSamUi();
    },
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!DIRECTOR_CLASSES.has(nodeType?.comfyClass || nodeData?.name || "")) return;
        const enter = function () {
            if (trackedDirectorNodes === 0) startSamUi();
            trackedDirectorNodes += 1;
        };
        const leave = function () {
            trackedDirectorNodes = Math.max(0, trackedDirectorNodes - 1);
            if (trackedDirectorNodes === 0) stopSamUi();
        };
        directorNodeEvent(nodeType, "onNodeCreated", enter);
        directorNodeEvent(nodeType, "onConfigure", enter);
        directorNodeEvent(nodeType, "onRemoved", leave);
    },
    nodeCreated() {
        scheduleScan();
    },
    loadedGraphNode() {
        scheduleScan();
    },
});
