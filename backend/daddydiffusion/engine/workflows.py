"""Build ComfyUI API-format graphs for each model family.

The graphs mirror the official templates:
- Z-Image-Turbo: Comfy-Org/workflow_templates ``image_z_image_turbo.json``
- Qwen-Image 2.1 (+Turbo): ``image_qwen_image_2_1_t2i.json`` / ``..._turbo_t2i.json``
- Uncensored Omni: chatrlabs' ``ComfyUI_workflows/*-t2i-example.json``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..catalog import FILES, ModelDef, Variant


@dataclass(frozen=True)
class GenParams:
    model_id: str
    variant_id: str
    addon_id: str | None
    prompt: str
    negative_prompt: str
    width: int
    height: int
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    seed: int
    filename_prefix: str = "dd/img"


class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}

    def add(self, class_type: str, **inputs: Any) -> str:
        nid = str(len(self.nodes) + 1)
        self.nodes[nid] = {"class_type": class_type, "inputs": inputs}
        return nid


def out(nid: str, slot: int = 0) -> list:
    return [nid, slot]


@dataclass(frozen=True)
class BuiltGraph:
    graph: dict[str, dict[str, Any]]
    sampler_node: str  # node whose `progress` events track denoising steps


def build(model: ModelDef, variant: Variant, p: GenParams) -> BuiltGraph:
    if model.family == "zimage":
        return _zimage(model, variant, p)
    if model.family == "qwen21":
        return _qwen21(model, variant, p)
    raise ValueError(f"No workflow for family {model.family!r}")


def _loaders(g: Graph, variant: Variant, clip_type: str) -> tuple[str, str, str]:
    unet = g.add("UNETLoader", unet_name=FILES[variant.unet].filename, weight_dtype="default")
    clip = g.add("CLIPLoader", clip_name=FILES[variant.text_encoder].filename, type=clip_type, device="default")
    vae = g.add("VAELoader", vae_name=FILES[variant.vae].filename)
    return unet, clip, vae


def _zimage(model: ModelDef, variant: Variant, p: GenParams) -> BuiltGraph:
    g = Graph()
    unet, clip, vae = _loaders(g, variant, "lumina2")
    m = g.add("ModelSamplingAuraFlow", model=out(unet), shift=3.0)
    pos = g.add("CLIPTextEncode", text=p.prompt, clip=out(clip))
    if p.cfg > 1.0 and p.negative_prompt.strip():
        neg = g.add("CLIPTextEncode", text=p.negative_prompt, clip=out(clip))
    else:
        neg = g.add("ConditioningZeroOut", conditioning=out(pos))
    latent = g.add("EmptySD3LatentImage", width=p.width, height=p.height, batch_size=1)
    ks = g.add(
        "KSampler",
        model=out(m), positive=out(pos), negative=out(neg), latent_image=out(latent),
        seed=p.seed, steps=p.steps, cfg=p.cfg, sampler_name=p.sampler, scheduler=p.scheduler, denoise=1.0,
    )
    dec = g.add("VAEDecode", samples=out(ks), vae=out(vae))
    g.add("SaveImage", images=out(dec), filename_prefix=p.filename_prefix)
    return BuiltGraph(g.nodes, ks)


def _qwen21(model: ModelDef, variant: Variant, p: GenParams) -> BuiltGraph:
    g = Graph()
    unet, clip, vae = _loaders(g, variant, "qwen_image")
    m = unet
    if p.addon_id:
        addon = model.addon(p.addon_id)
        m = g.add("LoraLoaderModelOnly", model=out(m), lora_name=FILES[addon.file].filename, strength_model=addon.strength)
    m = g.add("QwenImage21Cache", model=out(m), device="auto", dtype="default")
    if model.flux_shift:
        max_shift, base_shift = model.flux_shift
        m = g.add("ModelSamplingFlux", model=out(m), max_shift=max_shift, base_shift=base_shift, width=p.width, height=p.height)
    enc = g.add("TextEncodeQwenImage21", clip=out(clip), prompt=p.prompt, negative_prompt=p.negative_prompt, resolution=1024)
    latent = g.add("EmptyLatentImage", width=p.width, height=p.height, batch_size=1)

    if variant.manual_sigmas:
        sigmas = g.add("ManualSigmas", sigmas=variant.manual_sigmas)
        noise = g.add("RandomNoise", noise_seed=p.seed)
        sampler = g.add("KSamplerSelect", sampler_name=p.sampler)
        guider = g.add("CFGGuider", model=out(m), positive=out(enc, 0), negative=out(enc, 1), cfg=p.cfg)
        ks = g.add("SamplerCustomAdvanced", noise=out(noise), guider=out(guider), sampler=out(sampler), sigmas=out(sigmas), latent_image=out(latent))
    else:
        ks = g.add(
            "KSampler",
            model=out(m), positive=out(enc, 0), negative=out(enc, 1), latent_image=out(latent),
            seed=p.seed, steps=p.steps, cfg=p.cfg, sampler_name=p.sampler, scheduler=p.scheduler, denoise=1.0,
        )
    dec = g.add("VAEDecode", samples=out(ks), vae=out(vae))
    g.add("SaveImage", images=out(dec), filename_prefix=p.filename_prefix)
    return BuiltGraph(g.nodes, ks)
