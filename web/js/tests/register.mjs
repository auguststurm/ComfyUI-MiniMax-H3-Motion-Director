// Node test bootstrap: registers the ./scripts/* loader hook before any test
// module imports a frontend file that pulls ../../scripts/app.js or api.js.
import { register } from "node:module";

register("./scripts_loader.mjs", import.meta.url);
