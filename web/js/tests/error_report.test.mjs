// Phase 3 async error surface tests (003-harden): reportOperationError routing,
// AbortError silence, modal-fallback chain, and banner reset semantics.
// Runs under `node --import ./tests/register.mjs --test tests/*.test.mjs`.
import { test, mock } from "node:test";
import assert from "node:assert/strict";

import {
    reportOperationError,
    clearOperationError,
} from "../minimax_error_report.mjs";
import { getActiveDirectorModal } from "../minimax_director_modal.js?boot=live_results_v2";

function controllerStub() {
    const calls = [];
    return {
        calls,
        setOperationError(message) { calls.push(["set", message]); },
        clearOperationError() { calls.push(["clear"]); },
    };
}

function editorStub(controller) {
    return { _directorModalController: controller };
}

function withActiveModal(controller, run) {
    const previous = globalThis.__MMX_ACTIVE_DIRECTOR_MODAL__;
    const modalApi = { isOpen: true, ...controller };
    globalThis.__MMX_ACTIVE_DIRECTOR_MODAL__ = modalApi;
    try {
        run(modalApi);
    } finally {
        globalThis.__MMX_ACTIVE_DIRECTOR_MODAL__ = previous ?? null;
    }
}

test("routes to editor._directorModalController.setOperationError with formatted message", () => {
    const controller = controllerStub();
    const consoleMock = mock.method(console, "error", () => {});
    try {
        reportOperationError(editorStub(controller), "Upload image", new Error("disk full"));
        assert.deepEqual(controller.calls, [["set", "Upload image: disk full"]]);
        assert.equal(consoleMock.mock.callCount(), 1);
    } finally {
        consoleMock.mock.restore();
    }
});

test("falls back to the active open modal when editor is omitted", () => {
    const consoleMock = mock.method(console, "error", () => {});
    try {
        withActiveModal(controllerStub(), (modalApi) => {
            reportOperationError(null, "Probe video", new Error("timeout"));
            assert.deepEqual(modalApi.calls, [["set", "Probe video: timeout"]]);
            // The exported getter agrees with the injected mirror.
            assert.equal(getActiveDirectorModal()?.setOperationError, modalApi.setOperationError);
        });
    } finally {
        consoleMock.mock.restore();
    }
});

test("is console-only when no editor and no modal is open", () => {
    const previous = globalThis.__MMX_ACTIVE_DIRECTOR_MODAL__;
    globalThis.__MMX_ACTIVE_DIRECTOR_MODAL__ = null;
    const consoleMock = mock.method(console, "error", () => {});
    try {
        reportOperationError(undefined, "Upload video", new Error("offline"));
        assert.equal(consoleMock.mock.callCount(), 1);
        const [prefix, message] = consoleMock.mock.calls[0].arguments;
        assert.equal(prefix, "[MiniMax H3 Motion Director]");
        assert.equal(message, "Upload video: offline");
    } finally {
        consoleMock.mock.restore();
        globalThis.__MMX_ACTIVE_DIRECTOR_MODAL__ = previous ?? null;
    }
});

test("AbortError is silent: no banner, no console error", () => {
    const controller = controllerStub();
    const abort = Object.assign(new Error("user cancelled"), { name: "AbortError" });
    const consoleMock = mock.method(console, "error", () => {});
    try {
        reportOperationError(editorStub(controller), "Preview segment", abort);
        assert.deepEqual(controller.calls, []);
        assert.equal(consoleMock.mock.callCount(), 0);
    } finally {
        consoleMock.mock.restore();
    }
});

test("clearOperationError resets banner state via the editor controller and mirror", () => {
    const controller = controllerStub();
    clearOperationError(editorStub(controller));
    assert.deepEqual(controller.calls, [["clear"]]);
    const consoleMock = mock.method(console, "error", () => {});
    try {
        withActiveModal(controllerStub(), (modalApi) => {
            clearOperationError(undefined);
            assert.deepEqual(modalApi.calls, [["clear"]]);
        });
    } finally {
        consoleMock.mock.restore();
    }
});
