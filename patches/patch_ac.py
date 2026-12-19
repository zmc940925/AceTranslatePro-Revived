# -*- coding: utf-8 -*-
"""Patch llama.cpp b13489 sources to expose the b10290 ABI used by AceTranslatePro."""
import re, os, glob, io, argparse

_ap = argparse.ArgumentParser(
    description="Patch a llama.cpp source tree so it exposes the b10290 ABI used by AceTranslatePro.")
_ap.add_argument("--root", default=r"D:\build\llama-ac",
                 help="llama.cpp source tree to patch in place (default: D:\\build\\llama-ac)")
root = os.path.abspath(_ap.parse_args().root)
if not os.path.isdir(root):
    raise SystemExit(f"source tree not found: {root}")

# ---------------------------------------------------------------- 1. renames
renames = [
    ("llama_model_default_params",   "llama_model_default_params_x"),
    ("llama_context_default_params", "llama_context_default_params_x"),
    ("llama_model_load_from_file",   "llama_model_load_from_file_x"),
    ("llama_init_from_model",        "llama_init_from_model_x"),
]
targets = [os.path.join(root, "include", "llama.h")]
for pat in ("src/**/*.cpp", "src/**/*.h", "common/**/*.cpp", "common/**/*.h"):
    targets += glob.glob(os.path.join(root, pat), recursive=True)

changed = []
for f in sorted(set(targets)):
    with open(f, encoding="utf-8", errors="ignore", newline="") as fh:
        s = fh.read()
    o = s
    for a, b in renames:
        s = re.sub(r"(?<![A-Za-z0-9_])" + a + r"(?![A-Za-z0-9_])", b, s)
    if s != o:
        with open(f, "w", encoding="utf-8", newline="") as fh:
            fh.write(s)
        changed.append(os.path.relpath(f, root))
print("renamed files:", len(changed))

# ---------------------------------------------------------------- 2. compat source
COMPAT = r'''// ac_abi_compat.cpp - b10290 ABI compatibility layer for AceTranslatePro.
// The application was linked against llama.cpp b10290: it passes/returns the
// b10290 llama_model_params / llama_context_params layouts by value and calls
// four entry points that have since changed or been removed. This file keeps
// the old ABI intact and forwards to the current implementation.

#include "llama.h"
#include "llama-context.h"
#include "llama-cparams.h"

#include <cstring>

// ---------------------------------------------------------------- b10290 layouts
struct ac_model_params_10290 {
    ggml_backend_dev_t * devices;
    const struct llama_model_tensor_buft_override * tensor_buft_overrides;
    int32_t n_gpu_layers;
    enum llama_split_mode split_mode;
    enum llama_load_mode  load_mode;
    int32_t main_gpu;
    const float * tensor_split;
    llama_progress_callback progress_callback;
    void * progress_callback_user_data;
    const struct llama_model_kv_override * kv_overrides;
    bool vocab_only;
    bool check_tensors;
    bool use_extra_bufts;
    bool no_host;
    bool no_alloc;
    bool load_mtp;
};

struct ac_context_params_10290 {
    uint32_t n_ctx;
    uint32_t n_batch;
    uint32_t n_ubatch;
    uint32_t n_seq_max;
    uint32_t n_rs_seq;
    uint32_t n_outputs_max;
    int32_t  n_threads;
    int32_t  n_threads_batch;

    enum llama_context_type      ctx_type;
    enum llama_rope_scaling_type rope_scaling_type;
    enum llama_pooling_type      pooling_type;
    enum llama_attention_type    attention_type;
    enum llama_flash_attn_type   flash_attn_type;

    float    rope_freq_base;
    float    rope_freq_scale;
    float    yarn_ext_factor;
    float    yarn_attn_factor;
    float    yarn_beta_fast;
    float    yarn_beta_slow;
    uint32_t yarn_orig_ctx;
    float    defrag_thold;              // removed upstream, dropped on conversion

    ggml_backend_sched_eval_callback cb_eval;
    void * cb_eval_user_data;

    enum ggml_type type_k;
    enum ggml_type type_v;

    ggml_abort_callback abort_callback;
    void *              abort_callback_data;

    bool embeddings;
    bool offload_kqv;
    bool no_perf;
    bool op_offload;
    bool swa_full;
    bool kv_unified;

    struct llama_sampler_seq_config * samplers;
    size_t                            n_samplers;

    struct llama_context * ctx_other;
};

// ---------------------------------------------------------------- conversions
static struct llama_model_params ac_to_new(const struct ac_model_params_10290 & o) {
    struct llama_model_params n = llama_model_default_params_x();
    n.devices                     = o.devices;
    n.tensor_buft_overrides       = o.tensor_buft_overrides;
    n.n_gpu_layers                = o.n_gpu_layers;
    n.split_mode                  = o.split_mode;
    n.load_mode                   = o.load_mode;
    n.main_gpu                    = o.main_gpu;
    n.tensor_split                = o.tensor_split;
    n.progress_callback           = o.progress_callback;
    n.progress_callback_user_data = o.progress_callback_user_data;
    n.kv_overrides                = o.kv_overrides;
    n.vocab_only                  = o.vocab_only;
    n.check_tensors               = o.check_tensors;
    n.use_extra_bufts             = o.use_extra_bufts;
    n.no_host                     = o.no_host;
    n.no_alloc                    = o.no_alloc;
    n.load_mtp                    = o.load_mtp;
    return n;
}

static struct ac_model_params_10290 ac_from_new(const struct llama_model_params & n) {
    struct ac_model_params_10290 o;
    std::memset(&o, 0, sizeof(o));
    o.devices                     = n.devices;
    o.tensor_buft_overrides       = n.tensor_buft_overrides;
    o.n_gpu_layers                = n.n_gpu_layers;
    o.split_mode                  = n.split_mode;
    o.load_mode                   = n.load_mode;
    o.main_gpu                    = n.main_gpu;
    o.tensor_split                = n.tensor_split;
    o.progress_callback           = n.progress_callback;
    o.progress_callback_user_data = n.progress_callback_user_data;
    o.kv_overrides                = n.kv_overrides;
    o.vocab_only                  = n.vocab_only;
    o.check_tensors               = n.check_tensors;
    o.use_extra_bufts             = n.use_extra_bufts;
    o.no_host                     = n.no_host;
    o.no_alloc                    = n.no_alloc;
    o.load_mtp                    = n.load_mtp;
    return o;
}

static struct llama_context_params ac_to_new(const struct ac_context_params_10290 & o) {
    struct llama_context_params n = llama_context_default_params_x();
    n.n_ctx                 = o.n_ctx;
    n.n_batch               = o.n_batch;
    n.n_ubatch              = o.n_ubatch;
    n.n_seq_max             = o.n_seq_max;
    n.n_rs_seq              = o.n_rs_seq;
    n.n_outputs_max         = o.n_outputs_max;
    n.n_threads             = o.n_threads;
    n.n_threads_batch       = o.n_threads_batch;
    n.ctx_type              = o.ctx_type;
    n.rope_scaling_type     = o.rope_scaling_type;
    n.pooling_type          = o.pooling_type;
    n.attention_type        = o.attention_type;
    n.flash_attn_type       = o.flash_attn_type;
    n.rope_freq_base        = o.rope_freq_base;
    n.rope_freq_scale       = o.rope_freq_scale;
    n.yarn_ext_factor       = o.yarn_ext_factor;
    n.yarn_attn_factor      = o.yarn_attn_factor;
    n.yarn_beta_fast        = o.yarn_beta_fast;
    n.yarn_beta_slow        = o.yarn_beta_slow;
    n.yarn_orig_ctx         = o.yarn_orig_ctx;
    n.cb_eval               = o.cb_eval;
    n.cb_eval_user_data     = o.cb_eval_user_data;
    n.type_k                = o.type_k;
    n.type_v                = o.type_v;
    n.abort_callback        = o.abort_callback;
    n.abort_callback_data   = o.abort_callback_data;
    n.embeddings            = o.embeddings;
    n.offload_kqv           = o.offload_kqv;
    n.no_perf               = o.no_perf;
    n.op_offload            = o.op_offload;
    n.swa_full              = o.swa_full;
    n.kv_unified            = o.kv_unified;
    n.samplers              = o.samplers;
    n.n_samplers            = o.n_samplers;
    n.ctx_other             = o.ctx_other;
    return n;
}

static struct ac_context_params_10290 ac_from_new(const struct llama_context_params & n) {
    struct ac_context_params_10290 o;
    std::memset(&o, 0, sizeof(o));
    o.n_ctx                 = n.n_ctx;
    o.n_batch               = n.n_batch;
    o.n_ubatch              = n.n_ubatch;
    o.n_seq_max             = n.n_seq_max;
    o.n_rs_seq              = n.n_rs_seq;
    o.n_outputs_max         = n.n_outputs_max;
    o.n_threads             = n.n_threads;
    o.n_threads_batch       = n.n_threads_batch;
    o.ctx_type              = n.ctx_type;
    o.rope_scaling_type     = n.rope_scaling_type;
    o.pooling_type          = n.pooling_type;
    o.attention_type        = n.attention_type;
    o.flash_attn_type       = n.flash_attn_type;
    o.rope_freq_base        = n.rope_freq_base;
    o.rope_freq_scale       = n.rope_freq_scale;
    o.yarn_ext_factor       = n.yarn_ext_factor;
    o.yarn_attn_factor      = n.yarn_attn_factor;
    o.yarn_beta_fast        = n.yarn_beta_fast;
    o.yarn_beta_slow        = n.yarn_beta_slow;
    o.yarn_orig_ctx         = n.yarn_orig_ctx;
    o.cb_eval               = n.cb_eval;
    o.cb_eval_user_data     = n.cb_eval_user_data;
    o.type_k                = n.type_k;
    o.type_v                = n.type_v;
    o.abort_callback        = n.abort_callback;
    o.abort_callback_data   = n.abort_callback_data;
    o.embeddings            = n.embeddings;
    o.offload_kqv           = n.offload_kqv;
    o.no_perf               = n.no_perf;
    o.op_offload            = n.op_offload;
    o.swa_full              = n.swa_full;
    o.kv_unified            = n.kv_unified;
    o.samplers              = n.samplers;
    o.n_samplers            = n.n_samplers;
    o.ctx_other             = n.ctx_other;
    return o;
}

// ---------------------------------------------------------------- old entry points
extern "C" LLAMA_API struct ac_model_params_10290 llama_model_default_params(void) {
    return ac_from_new(llama_model_default_params_x());
}

extern "C" LLAMA_API struct ac_context_params_10290 llama_context_default_params(void) {
    return ac_from_new(llama_context_default_params_x());
}

extern "C" LLAMA_API struct llama_model * llama_model_load_from_file(
        const char * path_model, struct ac_model_params_10290 params) {
    return llama_model_load_from_file_x(path_model, ac_to_new(params));
}

extern "C" LLAMA_API struct llama_model * llama_load_model_from_file(
        const char * path_model, struct ac_model_params_10290 params) {
    return llama_model_load_from_file_x(path_model, ac_to_new(params));
}

extern "C" LLAMA_API void llama_free_model(struct llama_model * model) {
    llama_model_free(model);
}

extern "C" LLAMA_API struct llama_context * llama_init_from_model(
        struct llama_model * model, struct ac_context_params_10290 params) {
    return llama_init_from_model_x(model, ac_to_new(params));
}

extern "C" LLAMA_API struct llama_context * llama_new_context_with_model(
        struct llama_model * model, struct ac_context_params_10290 params) {
    return llama_init_from_model_x(model, ac_to_new(params));
}

// old C++-linked accessor, mangled exactly as b10290 exported it
struct llama_context * llama_get_ctx_other(struct llama_context * ctx) {
    return ctx->get_cparams().ctx_other;
}

// ---------------------------------------------------------------- alias targets
// The eight symbols below already exist in the current library under their C
// names; these thin wrappers give the linker a stable internal symbol for the
// old C++-mangled export names listed in ac_abi_compat.def.
extern "C" float * ac_alias_get_embeddings_layer_inp(struct llama_context * ctx, uint32_t lid) {
    return llama_get_embeddings_layer_inp(ctx, lid);
}
extern "C" void ac_alias_set_embeddings_layer_inp(struct llama_context * ctx, uint32_t lid, bool v) {
    llama_set_embeddings_layer_inp(ctx, lid, v);
}
extern "C" float * ac_alias_get_embeddings_nextn(struct llama_context * ctx) {
    return llama_get_embeddings_nextn(ctx);
}
extern "C" float * ac_alias_get_embeddings_nextn_ith(struct llama_context * ctx, int32_t i) {
    return llama_get_embeddings_nextn_ith(ctx, i);
}
extern "C" void ac_alias_set_embeddings_nextn(struct llama_context * ctx, bool v, bool m) {
    llama_set_embeddings_nextn(ctx, v, m);
}
extern "C" void ac_alias_set_nextn_layer_offset(struct llama_context * ctx, int32_t off) {
    llama_set_nextn_layer_offset(ctx, off);
}
extern "C" const int32_t * ac_alias_model_target_layer_ids(const struct llama_model * m) {
    return llama_model_target_layer_ids(m);
}
extern "C" uint32_t ac_alias_model_target_layer_ids_n(const struct llama_model * m) {
    return llama_model_target_layer_ids_n(m);
}
'''

with open(os.path.join(root, "src", "ac_abi_compat.cpp"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write(COMPAT)
print("wrote src/ac_abi_compat.cpp")

# ---------------------------------------------------------------- 3. def file
DEF = r'''LIBRARY llama
EXPORTS
    ?llama_get_ctx_other@@YAPEAUllama_context@@PEAU1@@Z
    ?llama_get_embeddings_layer_inp@@YAPEAMPEAUllama_context@@I@Z=ac_alias_get_embeddings_layer_inp
    ?llama_set_embeddings_layer_inp@@YAXPEAUllama_context@@I_N@Z=ac_alias_set_embeddings_layer_inp
    ?llama_get_embeddings_nextn@@YAPEAMPEAUllama_context@@@Z=ac_alias_get_embeddings_nextn
    ?llama_get_embeddings_nextn_ith@@YAPEAMPEAUllama_context@@H@Z=ac_alias_get_embeddings_nextn_ith
    ?llama_set_embeddings_nextn@@YAXPEAUllama_context@@_N1@Z=ac_alias_set_embeddings_nextn
    ?llama_set_nextn_layer_offset@@YAXPEAUllama_context@@H@Z=ac_alias_set_nextn_layer_offset
    ?llama_model_target_layer_ids@@YAPEBHPEBUllama_model@@@Z=ac_alias_model_target_layer_ids
    ?llama_model_target_layer_ids_n@@YAIPEBUllama_model@@@Z=ac_alias_model_target_layer_ids_n
'''
with open(os.path.join(root, "src", "ac_abi_compat.def"), "w", encoding="utf-8", newline="\r\n") as fh:
    fh.write(DEF)
print("wrote src/ac_abi_compat.def")

# ---------------------------------------------------------------- 4. patch CMakeLists
cm = os.path.join(root, "src", "CMakeLists.txt")
with open(cm, encoding="utf-8", newline="") as fh:
    src = fh.read()
if "ac_abi_compat.cpp" not in src:
    anchor = "configure_file(llama-version.h.in"
    inject = (
        "set_source_files_properties(ac_abi_compat.cpp PROPERTIES SKIP_UNITY_BUILD_INCLUSION ON)\n"
        "target_sources(llama PRIVATE ac_abi_compat.cpp ac_abi_compat.def)\n\n"
    )
    idx = src.index(anchor)
    src = src[:idx] + inject + src[idx:]
    with open(cm, "w", encoding="utf-8", newline="") as fh:
        fh.write(src)
    print("patched src/CMakeLists.txt")
else:
    print("CMakeLists already patched")
