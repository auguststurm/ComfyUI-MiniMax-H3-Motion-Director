// Phase 1 dual-contract regression tests (003-harden, frontend side).
// Runs under `node --import ./tests/register.mjs --test tests/*.test.mjs`.
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

import { t } from "../minimax_i18n.js";
import { makeSafeId } from "../minimax_upload_id.mjs";

const WEB_JS_ROOT = new URL("../", import.meta.url);

// ---------------------------------------------------------------------------
// i18n contract: t() falls back to the key and interpolates {vars}
// ---------------------------------------------------------------------------

test("t() returns the key on miss and interpolates {n} vars", () => {
    assert.equal(t("__no_such_key__"), "__no_such_key__");
    assert.equal(t("__missing_{n}_x", { n: 7 }), "__missing_7_x");
});

// ---------------------------------------------------------------------------
// ?boot= query-stamped import parity (split-singleton guard)
// ---------------------------------------------------------------------------

function readWebJs(name) {
    return readFileSync(new URL(name, WEB_JS_ROOT), "utf8");
}

function listWebJsModules() {
    return readdirSync(WEB_JS_ROOT).filter((name) => /\.(js|mjs)$/.test(name));
}

const BOOT_SPEC_RE = /from\s+"(\.[^"]+\.mjs\?boot=[A-Za-z0-9_.-]+)"/g;

function bootParityByTarget() {
    const spec = new Map(); // target module -> Set of tokens
    for (const name of listWebJsModules()) {
        const source = readWebJs(name);
        for (const match of source.matchAll(/from\s+"\.\/([^"?' ]+)\?boot=([^"']+)"/g)) {
            const [, target, token] = match;
            if (!spec.has(target)) spec.set(target, new Set());
            spec.get(target).add(token);
        }
    }
    return spec;
}

test("every ?boot= target uses one identical token across all importers", () => {
    const parity = bootParityByTarget();
    assert.ok(parity.size > 0, "expected boot-token imports to exist");
    for (const [target, tokens] of parity) {
        assert.equal(
            tokens.size,
            1,
            `split module singleton risk: ${target} imported with tokens ${[...tokens].join(", ")}`,
        );
    }
});

test("?boot= tokens are kebab/num tokens, no stray characters", () => {
    for (const [, tokens] of bootParityByTarget()) {
        for (const token of tokens) {
            assert.match(token, /^[A-Za-z0-9_-]+$/);
        }
    }
});

// ---------------------------------------------------------------------------
// Extension registration guard contract
// ---------------------------------------------------------------------------

test("director extension registration guard matches across shell and recovery path", () => {
    const timeline = readWebJs("minimax_timeline.js");
    const enhancer = readWebJs("minimax_prompt_enhancer.js");
    const guard = "__MMX_MOTION_DIRECTOR_EXTENSION_REGISTERED__";
    for (const source of [timeline, enhancer]) {
        assert.ok(
            source.includes(`globalThis.${guard}`),
            "registration guard missing from a lifecycle carrier",
        );
    }
    // timeline sets the guard after app.registerExtension; the enhancer's
    // recovery timer reads it first and throws through its recovery import.
    assert.match(timeline, new RegExp(`${guard} = true;`));
    assert.match(
        enhancer,
        new RegExp(`if \\(globalThis\\.${guard}\\) return;`),
    );
    assert.match(enhancer, new RegExp(`if \\(!globalThis\\.${guard}\\)`));
});

// ---------------------------------------------------------------------------
// .mjs-only rule under web/js/tests/ (ComfyUI recursively loads **/*.js)
// ---------------------------------------------------------------------------

test("web/js/tests carries no .js files (ComfyUI loads **/*.js as extensions)", () => {
    const entries = readdirSync(new URL("./", import.meta.url));
    const jsFiles = entries.filter((name) => name.endsWith(".js"));
    assert.deepEqual(
        jsFiles,
        [],
        `move frontend test helpers to .mjs: ${jsFiles.join(", ")}`,
    );
});

// ---------------------------------------------------------------------------
// makeSafeId: LAN plain-HTTP safe IDs, no bare randomUUID call sites left
// ---------------------------------------------------------------------------

const SAFE_ID_RE = /^[A-Za-z0-9_-]+$/;

test("makeSafeId emits [A-Za-z0-9_-] only with and without crypto.randomUUID", () => {
    const withCrypto = makeSafeId("seg_");
    assert.match(withCrypto, SAFE_ID_RE);
    assert.ok(withCrypto.startsWith("seg_"));
    const plain = makeSafeId();
    assert.match(plain, SAFE_ID_RE);
});

test("makeSafeId falls back when crypto.randomUUID is missing (LAN plain HTTP)", () => {
    const original = globalThis.crypto;
    const restored = typeof original?.randomUUID === "function";
    try {
        Object.defineProperty(globalThis, "crypto", {
            value: {},
            configurable: true,
            writable: true,
        });
        for (let attempt = 0; attempt < 8; attempt += 1) {
            const id = makeSafeId("ml_");
            assert.match(id, SAFE_ID_RE);
            assert.ok(id.startsWith("ml_"));
        }
    } finally {
        if (restored) {
            Object.defineProperty(globalThis, "crypto", {
                value: original,
                configurable: true,
                writable: true,
            });
        }
    }
});

test("every module-level randomUUID call lives in minimax_upload_id.mjs", () => {
    for (const name of listWebJsModules()) {
        if (name === "minimax_upload_id.mjs") continue;
        const source = readWebJs(name);
        assert.doesNotMatch(
            source,
            /randomUUID\s*\(/,
            `bare randomUUID in ${name}; use makeSafeId from minimimax_upload_id.mjs`,
        );
    }
});
