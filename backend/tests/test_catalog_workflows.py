import pytest

from daddydiffusion import catalog
from daddydiffusion.engine.workflows import GenParams, build


def test_catalog_file_keys_exist():
    for key in catalog.all_referenced_keys():
        assert key in catalog.FILES, key


def test_local_filenames_unique_per_subdir():
    seen = {}
    for f in catalog.FILES.values():
        k = (f.subdir, f.filename)
        assert k not in seen, f"{f.key} collides with {seen.get(k)}"
        seen[k] = f.key


def test_presets_are_multiples_of_16():
    for m in catalog.MODELS:
        for p in m.presets:
            assert p.width % 16 == 0 and p.height % 16 == 0, (m.id, p)


def _params(model, variant, addon=None, cfg=None):
    d = variant.defaults or model.defaults
    return GenParams(
        model_id=model.id, variant_id=variant.id, addon_id=addon, prompt="a cat", negative_prompt="blurry",
        width=d.width, height=d.height, steps=d.steps, cfg=cfg if cfg is not None else d.cfg,
        sampler=d.sampler, scheduler=d.scheduler, seed=42,
    )


def _check_graph(built):
    g = built.graph
    assert built.sampler_node in g
    for nid, node in g.items():
        for v in node["inputs"].values():
            if isinstance(v, list):
                assert v[0] in g, f"node {nid} references missing node {v[0]}"
    types = [n["class_type"] for n in g.values()]
    assert types.count("SaveImage") == 1
    return types


@pytest.mark.parametrize("model", catalog.MODELS, ids=lambda m: m.id)
def test_every_variant_builds(model):
    for v in model.variants:
        types = _check_graph(build(model, v, _params(model, v)))
        assert "UNETLoader" in types and "VAEDecode" in types
        if v.manual_sigmas:
            assert "ManualSigmas" in types and "SamplerCustomAdvanced" in types
        else:
            assert "KSampler" in types
        for a in model.addons:
            types = _check_graph(build(model, v, _params(model, v, addon=a.id)))
            assert "LoraLoaderModelOnly" in types


def test_zimage_negative_only_with_cfg():
    m = catalog.get_model("z-image-turbo")
    v = m.variants[0]
    t1 = [n["class_type"] for n in build(m, v, _params(m, v, cfg=1.0)).graph.values()]
    assert "ConditioningZeroOut" in t1
    t2 = [n["class_type"] for n in build(m, v, _params(m, v, cfg=3.0)).graph.values()]
    assert t2.count("CLIPTextEncode") == 2


def test_uncensored_uses_flux_shift():
    m = catalog.get_model("qwen-image-2.1-uncensored-omni")
    g = build(m, m.variants[0], _params(m, m.variants[0])).graph
    shift = next(n for n in g.values() if n["class_type"] == "ModelSamplingFlux")
    assert shift["inputs"]["width"] == 768 and shift["inputs"]["height"] == 1152
