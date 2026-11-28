export const DIRECTOR_SECTION_IDS = Object.freeze([
    "bd_grp_sample",
    "bd_grp_motion",
    "mmx_postprocess_group",
    "bd_grp_perf",
]);

const COPY = Object.freeze({
    en: {
        sections: {
            bd_grp_sample: "Sampling Settings",
            bd_grp_motion: "Cross-Segment Continuity",
            mmx_postprocess_group: "Post Processing",
            bd_grp_perf: "Performance",
        },
        samplingStates: {
            internal: "Internal",
            external: "External",
            incomplete: "Incomplete",
        },
        widgets: {
            seed: "Seed",
            control_after_generate: "Control After Generate",
            "control after generate": "Control After Generate",
            steps: "Sampling Steps",
            sampler_name: "Internal Sampler",
            scheduler: "Scheduler",
            shift_video: "Video Sigma Shift",
            shift_audio: "Audio Sigma Shift",
            motion_context_enabled: "Motion Context",
            context_length: "Context Frames",
            pin_renorm_enabled: "Latent Scale Lock",
            mmx_pin_renorm_proxy: "Latent Scale Lock",
            source_overlap_frames: "Source Video Bridge",
            audio_context_enabled: "Continue Generated Audio",
            color_reanchor_enabled: "Color Re-anchor",
            mmx_global_refine_proxy: "Global Refine",
            mmx_face_refine_proxy: "Face Refine",
            clear_vram_between_segments: "Clear VRAM Between Segments",
        },
    },
});

function localeKey(_locale) {
    return "en"; // fixed; parameter kept for signature compatibility
}

export function sectionTitle(locale, sectionId) {
    const lang = localeKey(locale);
    return COPY[lang].sections[sectionId] || String(sectionId || "");
}

export function samplingHeaderText(locale, state) {
    const lang = localeKey(locale);
    const normalized = ["internal", "external", "incomplete"].includes(state)
        ? state
        : "internal";
    return `${COPY[lang].sections.bd_grp_sample}  [${COPY[lang].samplingStates[normalized]}]`;
}

export function localizedWidgetLabel(locale, name) {
    const lang = localeKey(locale);
    return COPY[lang].widgets[String(name || "")] || String(name || "");
}

export function shouldShowInternalSampling(state) {
    return state !== "external";
}
