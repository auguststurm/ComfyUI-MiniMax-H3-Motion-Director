// Shared LAN-safe unique-ID generator for upload sessions and segment IDs.
//
// Plain-HTTP LAN access (http://<lan-ip>:8188) is a non-Secure-Context where
// globalThis.crypto.randomUUID is undefined, so every ID path needs the
// time/random fallback below. The output is pure [A-Za-z0-9_-] with zero dots,
// matching the backend's dot-free upload_id allowlist.
export function makeSafeId(prefix = "") {
    if (typeof globalThis.crypto?.randomUUID === "function") {
        return `${prefix}${globalThis.crypto.randomUUID()}`;
    }
    return `${prefix}${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 12)}`;
}
