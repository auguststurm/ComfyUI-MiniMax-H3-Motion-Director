# Localization and local-only network

> **Status (2026-11-28):** Phases 1–3 complete. All web/js + director/ + lib/ + nodes/
> user-visible strings are English; only sanctioned legacy matchers / zh-output LLM
> branches / official zh A14B templates keep CJK (see "CJK kept on purpose").
> Docs phase (README/USER_GUIDE merge, README_zh + USER_GUIDE_zh deletion) and the
> `artifacts/live_ui_report.json` deletion are still **pending**, as is the final
> in-ComfyUI verification by the user. `requirements.txt` zh comments done.
> Verification used: `node --check` on every js/mjs, `ast.parse` on every py, plus
> live imports and legacy-value probes via `/tmp` scripts (`import_check.py`,
> `legacy_check.py`, `cjk_sweep.py`) — no test-suite runs, per user instruction.

**Repo:** `ComfyUI-MiniMax-H3-Motion-Director` (fork, privately maintained)
**Scope:** English-only UI and docs, and no cloud network activity from this extension. Nothing else.

Non-English text lives in three layers.

## Frontend — English-only
Keep the `t(key, vars)` lookup and `data-i18n*` DOM mechanism. Collapse the dictionary layer to a single English table. That preserves `{n}` template formatting and the DOM application path, and removes the locale-switch machinery.

- `web/js/minimax_i18n.js`: replace `ZH`+`EN` dicts with one `EN` table (same keys); `t()` → `EN[key] ?? key`. Keep exported names `getLocale/setLocale/toggleLocale/onLocaleChange/LOCALE_STORAGE_KEY` (many importers) but hardwire `"en"`; drop localStorage persistence and `detectDefaultLocale()` sniffing; `toggleLocale()` returns `"en"`. `taskDisplayLabel`/`aspectDisplayLabel` keep working off the single table; `applyI18nDom` unchanged.
- `minimax_mixed_i18n.mjs`, `minimax_material_library_i18n.mjs` → single English object, same export names.
- `minimax_director_sections_core.mjs` → `COPY` keeps only `en`; `localeKey()` → `"en"`.
- `minimax_output_ui.mjs` (`OUTPUT_TEXT` zh block), `minimax_postprocess_ui.mjs` (`POST_TEXT`, zh ternaries in `globalRefineSummary`/`faceRefineSummary` — keep `locale` params for signature stability, ignore them).
- `minimax_timeline.js` inline ternaries + `locale-en/zh` class toggles → always `locale-en`.
- `minimax_rtx_deblur_ui.js`, `minimax_sam_ui.js` (zh empty-state), `zz_minimax_audio_drive_ui.js` (zh COPY block), `zz_minimax_director_runtime_fix.js` (zh label-matching regexes — compat note below), `minimax_director_outputs.js`, `minimax_director_inputs.js` (badges, input-suffix labels), `minimax_image_batch.js` (prerendered zh fallback text in `data-i18n` elements), `minimax_r2v_common_ui.mjs` (shared-label), `minimax_mixed_ui.mjs` (drag-handle tooltip), `minimax_material_library_modal.mjs` (category fallback), `minimax_sampling_ui.js` (`DIRECTOR_GROUP_WIDGET_LAYOUT` zh labels — compat), `minimax_gen_timeline.js` (aspect labels — compat), `minimax_prompt_mentions.js` (comments only). `minimax_prompt_enhancer.js` only if that file remains after the network section.
- Saved-workflow compatibility:
  - BDGROUP widget values: Python defaults (`nodes/director_common.py:47,88`, `nodes/director.py:129,192,242`) are persisted; frontend relabels via `DIRECTOR_GROUP_LABEL_KEYS` → `t()` at load. Only the `minimax_sampling_ui.js` `DIRECTOR_GROUP_WIDGET_LAYOUT` fallback and the `minimax_director_sections.js:316` launcher matcher key off zh labels. Translate the Python defaults to English and update those two matchers together, with a legacy-zh fallback. No Python code reads BDGROUP values.
  - `task_type` combo: translate `lib/task_prompts.py` labels to English (e.g. `t2v — Text to Video`). The key-prefix split in `resolve_task_key`/`resolveTaskKey` keeps old zh-labeled workflows resolvable. Update default fallbacks (`director/plan.py:566`, `director/gen_timeline.py:402`, `director/fl2v_timeline.py:576`) to the new English label. Translate the combo tooltip in the same change.
  - Aspect-ratio labels (`minimax_gen_timeline.js:17-29` `RESOLUTION_ASPECTS`+`ALIAS`+`isCustomAspectRatio`): English-only list. The alias map needs both legacy-EN→new-EN and zh→new-EN entries so persisted widget values still match. `isCustomAspectRatio` keeps its zh-prefix `startsWith` check for old saved values. Python consumes width/height ints, so there is no Python label parse.
  - Material-library categories: `director/material_library.py:26-29` zh categories are stored in library JSON. Translate defaults to English and add a zh→en normalization in the Python read path (`_ensure_categories_document`/`_categories_for`) that also rewrites each `item.category`. User-created custom zh categories pass through untouched. Mirror the English lists in `minimax_material_library_i18n.mjs`.
- Prerendered HTML in template literals carrying zh without `data-i18n` → English text. Where a key exists, change only the fallback.
- Delete dead locale code only where nothing imports it (locale persistence, `detectDefaultLocale`, zh branches). Keep zh alias maps required for saved workflows.

## Backend strings — English

- `director/progress.py` `PHASE_LABELS` → English. The frontend reads `detail.phase_label` (`minimax_timeline.js:10025`) with only a generic fallback key, so the backend label is user-visible. Keep the `rtx_deblur` label, translated.
- Error/warning/report strings: `director/plan.py` (mode labels, export labels, modal notices, and report-visible labels at 495/700/826–858), `director/segment_continuity.py:298-300` only (the rest of that file's zh is comments), `director/segment_runtime.py:272` (`Frames X–Y`), `director/audio_export.py:287,310` plus 144/229/230 and the warnings block, `director/executor_core_legacy.py:509,1300,1314`, `director/material_library.py` (untitled fallbacks, default category, and the read-normalizer above), `director/gen_timeline.py:621`, `director/fl2v_timeline.py` error strings 592/597/612–613/664/741.
- Slot labels `lib/ref_images.py`, `lib/ref_videos.py`, `lib/ref_audios.py` (`Picture 1` / `Video 1` / `Audio 1`). Update the frontend references in the same change.
- Widget defaults/tooltips: `nodes/director_common.py` (`bd_grp_sample` default, VRAM-clean tooltip, source-images output description), `nodes/director.py:192` (`Advanced Sampling`). Update the JS label tables (`minimax_i18n.js` `widget.grp*`, sections COPY, `minimax_sampling_ui.js` layout) with the frontend compat change above.
- `lib/video_io.py` mojibake (`90掳` → `90°`).
- `requirements.txt`: the two zh comment lines → English.
- User-facing logs → English. Comments that mention zh terms get an English gloss.
- `lib/task_prompts.py`: labels → English. Rename `description_zh` → `description` and translate the values. Nothing in the repo reads `description_zh`.

## FL2V prompt wraps

These wraps are model-facing prompt text around the user's motion body.

- Translate `FLF/I2V/L2V_PROMPT_PREFIX/_SUFFIX` in `director/fl2v_timeline.py` to English. — **done**
- `stripFl2vPromptBody()` in `web/js/minimax_fl2v.js` strips both the new English wraps and the legacy zh wraps, including the legacy motion-header handling. Prompts saved by older builds still carry zh. — **done; new EN wraps + `Interlude:` header added to the strip list, duplicate zh re-emphasis entries removed, `fl2v_prompt_body_only()` still strips the legacy zh `中间过程：` header so old saved prompts round-trip**

## Docs — one English README and user guide

- Diff `README_zh.md` against `README.md` and merge any zh-only content into `README.md`.
- `README.md`: drop the language-switcher line and the bilingual tutorial line. zh remnants: line 1 `[简体中文](README_zh.md)`, line 9 bilingual teaser, line 11 `[简体中文](docs/USER_GUIDE_zh.md)`, plus six zh image-slot HTML comments. Translate those comments and fix the broken tutorial sentence.
- Delete `README_zh.md`.
- Merge zh-only guide content into `docs/USER_GUIDE.md` (`USER_GUIDE.md` also has one in-file zh line). Delete `docs/USER_GUIDE_zh.md`. Update the English guide's language line and `docs/images/tutorial/README.md` `_zh` refs.
- `docs/superpowers/**` is already English. Delete `artifacts/live_ui_report.json` (tracked stale snapshot; nothing in the repo generates it).
- `pyproject.toml` `readme = "README.md"` is already correct.
- Leave `NOTICE` and `LICENSES/*` as they are.

## Cloud network — off

The extension already makes no telemetry or update calls. The only outbound client code is the unwired prompt enhancer.

- Remove the Zhipu cloud endpoint (`https://open.bigmodel.cn`) from `lib/prompt_enhancer.py` and the matching JS provider constants. Do not leave it as a selectable provider.
- Leave the prompt enhancer unwired. Do not register its routes, widgets, or panel, and do not connect it to the executor.
- If the enhancer files stay, their remaining LLM URLs are loopback only (Ollama `127.0.0.1:11434`, OpenAI-compatible `127.0.0.1:8080`). English-only the panel copy and the output-language default (`director/prompt_enhance_runtime.py` `OUTPUT_LANGUAGE_ZH`; `web/js/minimax_prompt_enhancer.js` `DEFAULT_OUTPUT_LANGUAGE`).
- Add no version-update checks, registry pings, analytics, or crash reporters. Extension HTTP stays on ComfyUI's own server. ffmpeg/ffprobe stay local binaries via `imageio-ffmpeg`.
- README: a short local-only section. No telemetry, no update checks, no cloud calls. Optional LLM access is a user-configured loopback or LAN host only.

Widget and label pairs (`bd_grp_*` defaults, task-type labels, aspect labels) land together with their JS matchers. The enhancer cloud removal happens before any edit to `minimax_prompt_enhancer.js`. Docs can proceed alongside the string work.

## CJK kept on purpose

| Location | Reason |
|---|---|
| `lib/official_pe_templates.py` A14B system prompts + `_T2I_NOTE` | Official zh model-facing texts sent verbatim when the user picks Chinese output; the zh regex rewrites in `localize_enhance_template` match their exact wording |
| `lib/prompt_enhance_templates.py` zh branches (`_append_image_slot_rules`, `localize_enhance_template`, character-detail directives, `patch_rv2v_vision_intro` zh branch) + `OUTPUT_LANGUAGE_ZH` / legacy `CHARACTER_DETAIL_*` combo values | zh-output LLM variants and saved-widget legacy values (`normalize_output_language` / `normalize_character_detail_level` still parse them) |
| `director/prompt_enhance_media.py` CJK regexes and zh template branches | zh user-prompt parsing and zh-output LLM directives; EN branches mirror them |
| `lib/prompt_enhancer.py` zh-output system-prompt suffixes, `_sanitize_enhanced_prompt` zh regex, legacy `API_FORMAT_ZHIPU` / `OPENAI_COMPAT_MODE_STANDARD` stored values | zh-output LLM instructions, legacy stored combo values, LLM-output normalization |
| `director/fl2v_timeline.py` legacy zh wraps | Strip zh wraps from prompts saved by older builds. New wraps are English |
| `web/js/minimax_fl2v.js` `stripFl2vPromptBody` legacy zh entries | Front mirror of the above |
| `director/http_routes.py` `_SAFE_NAME` CJK range | Chinese-named media files sanitize to safe names |
| Legacy-value alias matchers (zh BDGROUP, launcher, aspect, task-type labels) | Saved workflows from before this change still resolve |
| `web/js/tests/*.mjs` legacy-value assertions | Test fixtures pin the legacy-zh compat behavior on purpose |

## Where the text is

| Layer | Files | Nature |
|---|---|---|
| Frontend i18n | `web/js/minimax_i18n.js`, `minimax_mixed_i18n.mjs`, `minimax_material_library_i18n.mjs`, plus the inline zh/en modules named above | Locale-switchable UI copy |
| Backend strings | `nodes/director_common.py`, `nodes/director.py`, `director/progress.py`, `director/plan.py`, `director/segment_continuity.py`, `director/segment_runtime.py`, `director/audio_export.py`, `director/executor_core_legacy.py`, `director/material_library.py`, `director/gen_timeline.py`, `director/fl2v_timeline.py`, `lib/task_prompts.py`, `lib/ref_{images,videos,audios}.py`, `lib/video_io.py` | Defaults, combo values, errors, progress labels, logs. Combo values are stored in saved workflows |
| Docs | `README.md`, `README_zh.md`, `docs/USER_GUIDE.md`, `docs/USER_GUIDE_zh.md`, `docs/images/tutorial/README.md`, `artifacts/live_ui_report.json` | Human docs and one stale snapshot |
| Cloud | `lib/prompt_enhancer.py`, `director/prompt_enhance_routes.py`, `web/js/minimax_prompt_enhancer.js` | The only outbound client code. Zhipu is `https://open.bigmodel.cn/api/paas/v4`. Frontend `fetch()` is same-origin. The enhancer is unwired at HEAD |

Functional Chinese that is not UI chrome:

- `director/fl2v_timeline.py` hard-lock prefixes/suffixes and the JS strip list in `web/js/minimax_fl2v.js`. These strings are sent to the model. The JS strip list and the Python wrap constants stay in lockstep.
- `director/prompt_enhance_media.py` CJK regexes. Parsing only.
- `director/http_routes.py` `_SAFE_NAME` keeps a CJK range so Chinese filenames sanitize cleanly.
