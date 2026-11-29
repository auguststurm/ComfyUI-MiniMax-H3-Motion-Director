// Module resolution hook: serves virtual ../../scripts/app.js and
// ../../scripts/api.js modules so frontend tests stay green on CI and on any
// machine where the repo-root `scripts` symlink is dangling (it points into
// the local ComfyUI venv). Real globals injected per test win over defaults.
const VIRTUAL_PREFIX = "mmx-virtual:";

function virtualModule(source, name) {
    return `\
const g = globalThis;
const target = g[${JSON.stringify(name)}];
export default target ?? {};
${source
    .trim()
    .split(";")
    .filter(Boolean)
    .map((key) => `export const ${key} = target?.[${JSON.stringify(key)}] ?? (() => {});`)
    .join("\n")}
`;
}

export async function resolve(specifier, context, nextResolve) {
    if (specifier.endsWith("/scripts/app.js") || specifier.endsWith("/scripts/api.js")) {
        return {
            url: `${VIRTUAL_PREFIX}${specifier}?app=${specifier.endsWith("/scripts/app.js")}`,
            shortCircuit: true,
        };
    }
    return nextResolve(specifier, context);
}

export function load(url, context, nextLoad) {
    if (!url.startsWith(VIRTUAL_PREFIX)) return nextLoad(url, context);
    const name = url.includes("app.js") ? "__MMX_TEST_APP__" : "__MMX_TEST_API__";
    return {
        format: "module",
        source: virtualModule("api; app;", name),
        shortCircuit: true,
    };
}
