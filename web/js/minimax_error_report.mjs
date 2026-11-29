// MiniMax H3 Motion Director — shared async operation error reporter.
//
// Routes every user-visible async failure into the Director modal's
// `.mmx-op-status` banner (visible on all four pages) while keeping
// console.error for developer depth. AbortError stays silent: user-initiated
// cancellation is intentional UX, not a failure (Phase 4 preview flows rely on
// this). runStatusEl / setRunError remain dedicated to generation runs.

import { getActiveDirectorModal } from "./minimax_director_modal.js?boot=live_results_v2";

const LOG_PREFIX = "[MiniMax H3 Motion Director]";

function resolveModal(editor) {
    const direct = editor?.setOperationError
        ? editor
        : editor?._directorModalController;
    if (direct?.setOperationError) return direct;
    const active = getActiveDirectorModal();
    if (active?.setOperationError) return active;
    return null;
}

/**
 * Report a failed async operation.
 * @param {object|null} [editor] editor or controller owning the modal; when
 *   omitted the currently open Director modal is used.
 * @param {string} operation human-readable operation label, e.g. "Upload image".
 * @param {unknown} error thrown value; AbortError instances stay silent.
 */
export function reportOperationError(editor, operation, error) {
    if (error?.name === "AbortError") return;
    const message = `${operation}: ${error?.message || String(error || "Unknown error")}`;
    // Developer detail stays on the console even when no modal is open to
    // receive the banner, so failures are never fully silent.
    console.error(LOG_PREFIX, message, error);
    resolveModal(editor)?.setOperationError(message);
}

/** Clear the operation banner (mirrors a click on its dismiss button). */
export function clearOperationError(editor) {
    const direct = editor?.clearOperationError
        ? editor
        : editor?._directorModalController;
    if (direct?.clearOperationError) {
        direct.clearOperationError();
        return;
    }
    getActiveDirectorModal()?.clearOperationError?.();
}