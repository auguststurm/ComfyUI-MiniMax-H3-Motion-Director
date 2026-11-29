// Phase 4 lifecycle tests (003-harden): teardown and symmetric re-arm of
// long-lived observers/listeners, pending-mount cancellation, and upload
// abort plumbing. Runs under `node --import ./tests/register.mjs --test`.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// ---------------------------------------------------------------------------
// Minimal DOM / MutationObserver / api stubs, installed before module import.
// ---------------------------------------------------------------------------

class FakeMutationObserver {
    static instances = [];
    constructor(callback) {
        this.callback = callback;
        this.observed = null;
        this.disconnected = false;
        FakeMutationObserver.instances.push(this);
    }
    observe(target, options) {
        this.observed = { target, options };
        this.disconnected = false;
    }
    disconnect() {
        this.disconnected = true;
    }
}

function installGlobal(name, value) {
    const previous = globalThis[name];
    globalThis[name] = value;
    return () => {
        if (previous === undefined) delete globalThis[name];
        else globalThis[name] = previous;
    };
}

function makeApiStub() {
    const events = new Map();
    return {
        addEventListener: (name, handler) => {
            if (!events.has(name)) events.set(name, new Set());
            events.get(name).add(handler);
        },
        removeEventListener: (name, handler) => {
            events.get(name)?.delete(handler);
        },
        listenerCount: (name) => events.get(name)?.size || 0,
    };
}

const WEB_JS = (name) => new URL(`../${name}`, import.meta.url);

// ---------------------------------------------------------------------------
// Static contract: outputs extension teardown + re-arm wiring exists.
// ---------------------------------------------------------------------------

test("director outputs extension stops and re-arms observers/listeners on Director lifecycle", () => {
    const outputsSource = readFileSync(WEB_JS("minimax_director_outputs.js"), "utf8");
    // Teardown helpers exist.
    assert.match(outputsSource, /function stopReportEnhancements\(/);
    assert.match(outputsSource, /function stopRefineEventListeners\(/);
    // Symmetric re-arm on Director create/configure, teardown on removal.
    const created = outputsSource.match(/onNodeCreated = nodeType\.prototype\.onNodeCreated;[\s\S]{0,400}?};/);
    assert.ok(created, "onNodeCreated chain missing");
    assert.match(created[0], /trackDirectorNode\(this\)/);
    const removed = outputsSource.match(/onRemoved = nodeType\.prototype\.onRemoved;[\s\S]{0,300}?};/);
    assert.ok(removed, "onRemoved chain missing");
    assert.match(removed[0], /untrackDirectorNode\(this\)/);
    // api listeners use named handlers so removeEventListener can pair.
    assert.match(outputsSource, /api\.removeEventListener\?\.\("minimax_motion_director_preview", handlePreviewEvent\)/);
    assert.match(outputsSource, /api\.removeEventListener\?\.\("minimax_motion_director_progress", handleProgressEvent\)/);
    // Observer disconnect + Map cleanup in the stop path.
    const stopFn = outputsSource.match(/function stopReportEnhancements\(\) \{[\s\S]*?\n\}/);
    assert.match(stopFn[0], /reportMutationObserver\?\.disconnect\?\.\(\)/);
    assert.match(stopFn[0], /reportEnhancements\.delete/);
});

// ---------------------------------------------------------------------------
// sam_ui: Map-based per-select observers, doc observer, locale unsubscription.
// ---------------------------------------------------------------------------

test("sam ui teardown disconnects document/per-select observers and locale sync; re-arms on new node", () => {
    const source = readFileSync(WEB_JS("minimax_sam_ui.js"), "utf8");
    assert.match(source, /const boundSelects = new Map\(\)/);
    assert.match(source, /function unbindAll\(\)/);
    // stop path disconnects the document observer, per-select observers, locale sub.
    const stopFn = source.match(/function stopSamUi\(\) \{[\s\S]*?\n\}/);
    assert.match(stopFn[0], /stopDocumentObserver\(\)/);
    assert.match(stopFn[0], /unbindAll\(\)/);
    assert.match(stopFn[0], /stopLocaleSync\?\.\(\)/);
    // symmetric re-arm hooks on the Director prototype chain
    assert.match(source, /directorNodeEvent\(nodeType, "onNodeCreated", enter\)/);
    assert.match(source, /directorNodeEvent\(nodeType, "onConfigure", enter\)/);
    assert.match(source, /directorNodeEvent\(nodeType, "onRemoved", leave\)/);
});

// ---------------------------------------------------------------------------
// rtx_deblur: locale subscription teardown via tracked Director count.
// ---------------------------------------------------------------------------

test("rtx deblur stops locale sync when last Director is removed and re-arms on create", () => {
    const source = readFileSync(WEB_JS("minimax_rtx_deblur_ui.js"), "utf8");
    assert.match(source, /const DIRECTOR_CLASSES = new Set\(\["MiniMaxH3MotionDirector", "ComfyMiniMaxH3MotionDirector"\]\)/);
    assert.match(source, /wrapDirectorLifecycle\(/);
    assert.match(source, /\["onNodeCreated", "onConfigure", "onRemoved"\]/);
    assert.match(source, /stopLocaleSync\?\.\(\);\s*\n\s*stopLocaleSync = null;/);
    assert.match(source, /if \(trackedDirectorNodes === 0 && !stopLocaleSync\) \{[\s\S]*?onLocaleChange\(/);
});

// ---------------------------------------------------------------------------
// material library: pending mount cancellation + modal observer teardown.
// ---------------------------------------------------------------------------

test("material library cancels pending mount on node removal and pins modal observer destroy", () => {
    const entry = readFileSync(WEB_JS("minimax_material_library.js"), "utf8");
    assert.match(entry, /function cancelPendingMount\(node\)/);
    assert.match(entry, /nodeType\.prototype\.onRemoved = function \(\) \{\s*\n\s*cancelPendingMount\(this\);/);
    const modalEntry = readFileSync(WEB_JS("minimax_material_library.js"), "utf8");
    // bindMaterialLibraryModalState stores its observer; destroy disconnects it.
    assert.match(modalEntry, /controller\._mmxModalStateObserver = observer/);
    assert.match(modalEntry, /_mmxModalStateObserver\?\.disconnect\?\.\(\)/);
});

// ---------------------------------------------------------------------------
// Upload abort plumbing across all four uploaders.
// ---------------------------------------------------------------------------

test("all four uploaders accept { signal } and abort paths exist on destroy/close", () => {
    const mixed = readFileSync(WEB_JS("minimax_mixed_ui_v2.mjs"), "utf8");
    assert.match(mixed, /async function uploadSmall\(file, signal\)/);
    assert.match(mixed, /async function uploadChunked\(file, onProgress, signal\)/);
    assert.match(mixed, /async function uploadInput\(file, \{ onProgress, signal \} = \{\}\)/);
    assert.match(mixed, /for \(const controller of activeUploadControllers\) controller\.abort\(\)/);

    const mlApi = readFileSync(WEB_JS("minimax_material_library_api.mjs"), "utf8");
    assert.match(mlApi, /async function uploadSmallMedia\(file, \{ type, category, title, signal \}\)/);
    assert.match(mlApi, /async function uploadChunkedMedia\(file, \{ type, category, title, onProgress, signal \}\)/);
    const mlModal = readFileSync(WEB_JS("minimax_material_library_modal.mjs"), "utf8");
    assert.match(mlModal, /const abortActiveUploads = \(\) => \{/);
    // close() aborts; controller destroy() aborts (the wrapped editor destroy
    // delegates here), so two call sites cover every destroy path.
    const abortCalls = (mlModal.match(/abortActiveUploads\(\)/g) || []).length;
    assert.ok(abortCalls >= 2, `close+destroy abort call sites expected; found ${abortCalls}`);

    const timeline = readFileSync(WEB_JS("minimax_timeline.js"), "utf8");
    assert.match(timeline, /async function uploadVideoChunked\(file, onProgress, signal\)/);
    assert.match(timeline, /async function uploadToInputSmart\(file, onProgress, signal\)/);
    assert.match(timeline, /async function uploadToInput\(file, signal\)/);
    assert.match(timeline, /for \(const controller of this\._activeUploadControllers \|\| \[\]\) controller\.abort\(\)/);

    const batch = readFileSync(WEB_JS("minimax_image_batch.js"), "utf8");
    assert.match(batch, /async function uploadChunked\(file, signal\)/);
    assert.match(batch, /async function uploadMedia\(file, signal\)/);
    assert.match(batch, /trackedBatchUpload\(editor, \(signal\) => uploadMedia\(file, signal\)\)/);
});

// ---------------------------------------------------------------------------
// Behavior: trackedBatchUpload registers a fresh controller per upload and
// removes it in finally; destroy-time abort hits every registered signal.
// ---------------------------------------------------------------------------

test("trackedBatchUpload registers a fresh controller and removes it in finally; abort reaches the signal", async () => {
    const batchSource = readFileSync(WEB_JS("minimax_image_batch.js"), "utf8");
    const fnSource = batchSource.match(/function trackedBatchUpload\(editor, run\) \{[\s\S]*?\n\}/)[0];
    const trackedBatchUpload = new Function(`Set; AbortController; ${fnSource}; return trackedBatchUpload;`)();

    const editor = {};
    const seen = [];
    const promise = trackedBatchUpload(editor, (signal) => {
        seen.push(signal);
        assert.ok(signal instanceof AbortSignal);
        return Promise.resolve("done");
    });
    assert.equal(editor._activeUploadControllers.size, 1, "controller registered for the in-flight upload");
    assert.equal(await promise, "done");
    assert.equal(editor._activeUploadControllers.size, 0, "controller removed in finally");

    let aborted = false;
    const pending = trackedBatchUpload(editor, (signal) => {
        signal.addEventListener?.("abort", () => { aborted = true; });
        return new Promise(() => {});
    });
    for (const controller of editor._activeUploadControllers) controller.abort();
    assert.ok([...editor._activeUploadControllers][0]?.signal?.aborted ?? true);
    assert.ok(aborted, "destroy-style abort must fire the in-flight upload's signal");
    pending.catch(() => {});
    assert.equal(editor._activeUploadControllers.size, 1, "pending upload stays tracked until its own finally");
});

// ---------------------------------------------------------------------------
// Behavior: mixed ui destroy aborts every in-flight controller (Phase 3's
// AbortError silence makes the cancellation invisible to the error banner).
// ---------------------------------------------------------------------------

test("mixed ui destroy aborts in-flight upload controllers and resets the set", () => {
    const mixedSource = readFileSync(WEB_JS("minimax_mixed_ui_v2.mjs"), "utf8");
    const destroyBody = mixedSource.match(/destroy\(\) \{[\s\S]*?activeUploadControllers = new Set\(\);[\s\S]*?\n        \},/);
    assert.ok(destroyBody, "mixed destroy must abort and reset activeUploadControllers");
    assert.match(destroyBody[0], /controller\.abort\(\)/);
    // AbortError passes through the chunk wrapper untouched (Phase 3 contract).
    assert.match(mixedSource, /if \(error\?\.name === "AbortError"\) throw error;/);
});

