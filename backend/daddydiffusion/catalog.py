"""Declarative catalog of downloadable models.

A *model* has one or more *variants* (precision / speed trade-offs). Each
variant is a set of files that land in the ComfyUI model folders. Files are
referenced by key so shared components (e.g. the Qwen3-VL text encoder used by
both Qwen-Image 2.1 models) are downloaded only once.

Sizes and revisions were taken from the Hugging Face API; revisions are pinned
so a repo update can never silently change what the app downloads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Family = Literal["zimage", "qwen21"]

REV_COMFY_QWEN21 = "aacf31a6d48e707f352ecba714cee0680da3479b"
REV_COMFY_ZIMAGE = "6fc90a3b1b653e935a0d175e260736de25b84df5"
REV_CHATR_QUANT = "79d823a994650dd1d9ba3222f2950a4cc088570a"
REV_CHATR_LORA = "63a5339deed64c829baef5600c8c199c64d18a58"


@dataclass(frozen=True)
class ModelFile:
    key: str
    repo: str
    revision: str
    path: str  # path inside the HF repo
    subdir: str  # ComfyUI models/<subdir>
    size: int

    @property
    def filename(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.path}"


@dataclass(frozen=True)
class GenDefaults:
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    width: int = 1024
    height: int = 1024
    negative_prompt: str = ""


@dataclass(frozen=True)
class Variant:
    id: str
    name: str
    description: str
    unet: str  # file key
    text_encoder: str
    vae: str
    defaults: GenDefaults | None = None  # overrides model defaults
    manual_sigmas: str | None = None  # fixed sigma schedule (distilled turbo checkpoints)
    note: str = ""


@dataclass(frozen=True)
class Addon:
    """Optional LoRA that can be toggled on at generation time."""

    id: str
    name: str
    description: str
    file: str
    defaults: GenDefaults
    strength: float = 1.0


@dataclass(frozen=True)
class Preset:
    label: str
    width: int
    height: int


@dataclass(frozen=True)
class ModelDef:
    id: str
    name: str
    family: Family
    description: str
    license: str
    homepage: str
    defaults: GenDefaults
    variants: list[Variant]
    presets: list[Preset]
    addons: list[Addon] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    # (max_shift, base_shift) for a resolution-dependent ModelSamplingFlux patch.
    flux_shift: tuple[float, float] | None = None

    def variant(self, variant_id: str) -> Variant:
        for v in self.variants:
            if v.id == variant_id:
                return v
        raise KeyError(f"Unknown variant {variant_id!r} for model {self.id!r}")

    def addon(self, addon_id: str) -> Addon:
        for a in self.addons:
            if a.id == addon_id:
                return a
        raise KeyError(f"Unknown add-on {addon_id!r} for model {self.id!r}")


def _f(key: str, repo: str, rev: str, path: str, subdir: str, size: int) -> ModelFile:
    return ModelFile(key, repo, rev, path, subdir, size)


_ZI = "Comfy-Org/Z-Image-Turbo"
_QW = "Comfy-Org/Qwen-Image-2.1"
_CQ = "chatrlabs/Qwen-Image-2.1-Uncensored-Omni-Quantized"
_CL = "chatrlabs/Qwen-Image-2.1-Uncensored-Omni-LoRA-v0.1"

FILES: dict[str, ModelFile] = {
    f.key: f
    for f in [
        # --- Z-Image-Turbo ---
        _f("zi_unet_bf16", _ZI, REV_COMFY_ZIMAGE, "split_files/diffusion_models/z_image_turbo_bf16.safetensors", "diffusion_models", 12309866400),
        _f("zi_unet_int8", _ZI, REV_COMFY_ZIMAGE, "split_files/diffusion_models/z_image_turbo_int8_convrot.safetensors", "diffusion_models", 6201001296),
        _f("zi_unet_nvfp4", _ZI, REV_COMFY_ZIMAGE, "split_files/diffusion_models/z_image_turbo_nvfp4.safetensors", "diffusion_models", 4509509600),
        _f("zi_te_bf16", _ZI, REV_COMFY_ZIMAGE, "split_files/text_encoders/qwen_3_4b.safetensors", "text_encoders", 8044982048),
        _f("zi_te_fp8", _ZI, REV_COMFY_ZIMAGE, "split_files/text_encoders/qwen_3_4b_fp8_mixed.safetensors", "text_encoders", 5631994051),
        _f("zi_vae", _ZI, REV_COMFY_ZIMAGE, "split_files/vae/ae.safetensors", "vae", 335304388),
        # --- Qwen-Image 2.1 (shared text encoder + VAE) ---
        _f("qw_te_int8", _QW, REV_COMFY_QWEN21, "text_encoders/qwen3vl_8b_int8_convrot.safetensors", "text_encoders", 9350798360),
        _f("qw_vae", _QW, REV_COMFY_QWEN21, "vae/qwen_image_2.1_vae_bf16.safetensors", "vae", 675509688),
        _f("qw_unet_int8", _QW, REV_COMFY_QWEN21, "diffusion_models/qwen_image_2.1_int8_convrot.safetensors", "diffusion_models", 7256783064),
        _f("qw_unet_bf16", _QW, REV_COMFY_QWEN21, "diffusion_models/qwen_image_2.1_bf16.safetensors", "diffusion_models", 14230280616),
        _f("qw_unet_turbo_int8", _QW, REV_COMFY_QWEN21, "diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors", "diffusion_models", 7256787829),
        # --- chatrlabs Uncensored Omni ---
        _f("cq_unet_fp8", _CQ, REV_CHATR_QUANT, "qwen-image-2.1-step90000-FP8-comfy.safetensors", "diffusion_models", 7116789419),
        _f("cq_unet_nvfp4", _CQ, REV_CHATR_QUANT, "qwen-image-2.1-step90000-NVFP4-comfy.safetensors", "diffusion_models", 4197574792),
        _f("cq_unet_int8", _CQ, REV_CHATR_QUANT, "qwen-image-2.1-step90000-INT8-ConvRot-comfy.safetensors", "diffusion_models", 7256791144),
        _f("cq_lora_turbo8", _CL, REV_CHATR_LORA, "chatrlabs-omni-turbo-8step-fp32.safetensors", "loras", 671148320),
        _f("cq_lora_turbo4", _CQ, REV_CHATR_QUANT, "chatrlabs-omni-turbo-4step-fp32.safetensors", "loras", 671148320),
    ]
}

# Qwen-Image 2.1-Turbo 8-step schedule from the official Comfy-Org template.
QWEN21_TURBO_SIGMAS = "1.0, 0.978453, 0.95418, 0.926626, 0.89508, 0.845148, 0.704534, 0.414568, 0"

_QWEN_PRESETS = [
    Preset("1:1 · 1 MP", 1024, 1024),
    Preset("2:3 · 1 MP", 768, 1152),
    Preset("3:2 · 1 MP", 1152, 768),
    Preset("3:4 · 1 MP", 896, 1184),
    Preset("4:3 · 1 MP", 1184, 896),
    Preset("9:16 · 1 MP", 768, 1360),
    Preset("16:9 · 1 MP", 1360, 768),
    Preset("1:1 · 4 MP", 2048, 2048),
    Preset("3:4 · 4 MP", 1792, 2400),
    Preset("4:3 · 4 MP", 2400, 1792),
    Preset("2:3 · 4 MP", 1696, 2528),
    Preset("3:2 · 4 MP", 2528, 1696),
    Preset("9:16 · 4 MP", 1536, 2752),
    Preset("16:9 · 4 MP", 2752, 1536),
]

_ZIMAGE_PRESETS = [
    Preset("1:1", 1024, 1024),
    Preset("2:3", 832, 1248),
    Preset("3:2", 1248, 832),
    Preset("3:4", 896, 1152),
    Preset("4:3", 1152, 896),
    Preset("9:16", 768, 1344),
    Preset("16:9", 1344, 768),
    Preset("1:1 · 2 MP", 1440, 1440),
    Preset("2:3 · 2 MP", 1152, 1728),
    Preset("3:2 · 2 MP", 1728, 1152),
]

MODELS: list[ModelDef] = [
    ModelDef(
        id="z-image-turbo",
        name="Z-Image-Turbo",
        family="zimage",
        description="Tongyi-MAI's 6B distilled text-to-image model. Photorealistic, excellent text rendering, "
        "only 8 steps - the fastest model here.",
        license="Apache-2.0",
        homepage="https://huggingface.co/Tongyi-MAI/Z-Image-Turbo",
        defaults=GenDefaults(steps=8, cfg=1.0, sampler="res_multistep", scheduler="simple"),
        presets=_ZIMAGE_PRESETS,
        tags=["fast", "photoreal"],
        variants=[
            Variant("bf16", "BF16 (full quality)", "Original weights.", "zi_unet_bf16", "zi_te_bf16", "zi_vae"),
            Variant("int8", "INT8 ConvRot", "Half the size, near-identical quality.", "zi_unet_int8", "zi_te_fp8", "zi_vae"),
            Variant(
                "nvfp4",
                "NVFP4 (RTX 50)",
                "4-bit, fastest on Blackwell GPUs (RTX 50xx). Slightly lower quality.",
                "zi_unet_nvfp4",
                "zi_te_fp8",
                "zi_vae",
                note="Needs an RTX 50-series GPU for full speed.",
            ),
        ],
    ),
    ModelDef(
        id="qwen-image-2.1",
        name="Qwen-Image 2.1",
        family="qwen21",
        description="Alibaba Qwen's 2.1 image model (ComfyUI repack by Comfy-Org). Strong prompt following, "
        "typography and native 4 MP output. Uses a Qwen3-VL 8B text encoder.",
        license="Qwen Research License (non-commercial)",
        homepage="https://huggingface.co/Comfy-Org/Qwen-Image-2.1",
        defaults=GenDefaults(steps=25, cfg=1.0, sampler="euler", scheduler="simple"),
        presets=_QWEN_PRESETS,
        tags=["typography", "4MP"],
        variants=[
            Variant("int8", "INT8 ConvRot", "Official ComfyUI default. Best size/quality balance.", "qw_unet_int8", "qw_te_int8", "qw_vae"),
            Variant("bf16", "BF16 (full quality)", "14 GB transformer, swapped through RAM on 16 GB cards.", "qw_unet_bf16", "qw_te_int8", "qw_vae"),
            Variant(
                "turbo-int8",
                "Turbo INT8 (8 steps)",
                "Distilled 8-step checkpoint with a fixed sigma schedule. ~4x faster.",
                "qw_unet_turbo_int8",
                "qw_te_int8",
                "qw_vae",
                defaults=GenDefaults(steps=8, cfg=1.0, sampler="euler", scheduler="simple"),
                manual_sigmas=QWEN21_TURBO_SIGMAS,
            ),
        ],
    ),
    ModelDef(
        id="qwen-image-2.1-uncensored-omni",
        name="Qwen-Image 2.1 Uncensored Omni",
        family="qwen21",
        description="chatrlabs' fine-tune of Qwen-Image 2.1 (step 90000) without content filtering. "
        "Uses the Qwen-Image 2.1 text encoder and VAE from Comfy-Org.",
        license="Qwen Research License (non-commercial)",
        homepage="https://huggingface.co/chatrlabs/Qwen-Image-2.1-Uncensored-Omni-Quantized",
        defaults=GenDefaults(steps=35, cfg=5.0, sampler="er_sde", scheduler="simple", width=768, height=1152, negative_prompt=" "),
        presets=_QWEN_PRESETS,
        tags=["uncensored", "nsfw"],
        flux_shift=(0.6935483870967742, 0.5),  # from chatrlabs' reference ComfyUI workflows
        variants=[
            Variant("fp8", "FP8", "Recommended for RTX 40/50: native FP8 matmul, near-BF16 quality.", "cq_unet_fp8", "qw_te_int8", "qw_vae"),
            Variant(
                "nvfp4",
                "NVFP4 (RTX 50)",
                "4-bit, smallest and fastest on Blackwell. Visibly lower quality.",
                "cq_unet_nvfp4",
                "qw_te_int8",
                "qw_vae",
                note="Needs an RTX 50-series GPU for full speed.",
            ),
            Variant("int8", "INT8 ConvRot", "Good on RTX 30/40 cards without FP8 support.", "cq_unet_int8", "qw_te_int8", "qw_vae"),
        ],
        addons=[
            Addon(
                "turbo8",
                "Turbo LoRA · 8 steps",
                "Distillation LoRA: 8 steps at CFG 1.",
                "cq_lora_turbo8",
                GenDefaults(steps=8, cfg=1.0, sampler="euler", scheduler="simple", width=768, height=1152),
            ),
            Addon(
                "turbo4",
                "Turbo LoRA · 4 steps",
                "Fastest: 4 steps at CFG 1, some quality loss.",
                "cq_lora_turbo4",
                GenDefaults(steps=4, cfg=1.0, sampler="euler", scheduler="simple", width=768, height=1152),
            ),
        ],
    ),
]

MODELS_BY_ID = {m.id: m for m in MODELS}


def get_model(model_id: str) -> ModelDef:
    try:
        return MODELS_BY_ID[model_id]
    except KeyError:
        raise KeyError(f"Unknown model {model_id!r}") from None


def variant_file_keys(model: ModelDef, variant: Variant) -> list[str]:
    return [variant.unet, variant.text_encoder, variant.vae]


def all_referenced_keys() -> set[str]:
    keys: set[str] = set()
    for m in MODELS:
        for v in m.variants:
            keys.update(variant_file_keys(m, v))
        for a in m.addons:
            keys.add(a.file)
    return keys
