"""Model catalog: each file pinned to a Hugging Face commit and sha256, with its licence and memory needs."""
import hashlib, os, shutil, urllib.request
from run import ROOT

M = lambda **kw: kw
CATALOG = [
    M(key="vace13", title="Swap model · small (Wan2.1 VACE 1.3B)", info="Fast, 480p. The everyday model.", required=True,
      repo="Comfy-Org/Wan-2.1", rev="ddc3310a3aea914622253a6ef0f14b114ef62f3d",
      file="split_files/diffusion_models/wan2.1_vace_1.3B_fp16.safetensors", folder="diffusion_models", size=4309519800,
      sha256="640ccc0577e6a5d4bb15cd91b11b699ef914fc55f126c5a1c544e152130784f2", license="Apache-2.0", mem_gb=16, rec_gb=24),
    M(key="vace14", title="Swap model · large (Wan2.1 VACE 14B, 4-bit)", info="Much better on complex objects. Best with 32 GB of memory or more; slower than the small model.", required=False,
      repo="QuantStack/Wan2.1_14B_VACE-GGUF", rev="18432c8dcafd3170bc92ba933510b3bad440f3fe",
      file="Wan2.1_14B_VACE-Q4_K_M.gguf", folder="unet", size=11639453600,
      sha256="d03b2280e996172e55d91e8c41cc8a0c28fd89afc6ddbdb0572caa97fd8cc5a6", license="Apache-2.0", mem_gb=24, rec_gb=32),
    M(key="fast14", title="Fast mode for 14B (Lightx2v)", info="Step + CFG distill: the 14B model in ~4–6 steps.", required=False,
      repo="Kijai/WanVideo_comfy", rev="8260d429d19fd7a72304cad059160b95d843913f",
      file="Lightx2v/lightx2v_T2V_14B_cfg_step_distill_v2_lora_rank32_bf16.safetensors", folder="loras", size=319117968,
      sha256="78a7f8159726dd086e831aa428bc61eb0279dffe547e493641fe7cc40b5750ef", license="Apache-2.0", mem_gb=24),
    M(key="fast13_sf", title="Fast mode for 1.3B · alternative (Self-Forcing)", info="Used only if the rCM fast mode isn't installed (6 steps).", required=False,
      repo="Kijai/WanVideo_comfy", rev="8260d429d19fd7a72304cad059160b95d843913f",
      file="LoRAs/Wan2_1_self_forcing_1_3B/Wan2_1_self_forcing_dmd_1_3B_lora_rank_32_fp16.safetensors", folder="loras", size=91233416,
      sha256="c873cfe2f60d77d6e7fb787ce3ba728e19fbb958f21bf5d5da0ddfe7c37649db", license="Apache-2.0", mem_gb=16),
    M(key="fast13_rcm", title="Fast mode for the small model (rCM)", info="About 4x faster swaps in 4 steps, with the same look.", required=True,
      repo="Kijai/WanVideo_comfy", rev="8260d429d19fd7a72304cad059160b95d843913f",
      file="LoRAs/rCM/Wan_2_1_T2V_1_3B_480p_rCM_lora_average_rank_64_bf16.safetensors", folder="loras", size=186946252,
      sha256="1b6693d3bf6fd6cb0f504736f06c0b233122427b71b53ad38f01c921437ae8e9", license="Apache-2.0", mem_gb=16),
    M(key="remover", title="Clean remove (MiniMax-Remover)", info="Made for removing objects: a clean background instead of something new in the gap.", required=False,
      repo="Kijai/WanVideo_comfy", rev="8260d429d19fd7a72304cad059160b95d843913f",
      file="Wan2_1-MiniMaxRemover_1_3B_fp16.safetensors", folder="diffusion_models", size=2254156824,
      sha256="45e55f9a4f85ce26531cdb669fabc76a15d6d9e0d62a918de146bc401d786c5d", license="CC-BY-NC-4.0 · non-commercial use only", mem_gb=16, rec_gb=24),
    M(key="t5", title="Text encoder (UMT5-XXL, 5-bit)", info="Reads your description.", required=True,
      repo="city96/umt5-xxl-encoder-gguf", rev="b535255bee98c2b0a59ea7c0ae2dcd0c6657b3b7",
      file="umt5-xxl-encoder-Q5_K_M.gguf", folder="text_encoders", size=4145878880,
      sha256="eaea358bb438c5d211721a4feecc162000e3636e9cb96f51e216f1f44ebd12ce", license="Apache-2.0", mem_gb=16),
    M(key="vae", title="Video decoder (Wan 2.1 VAE)", info="Turns the result into frames.", required=True,
      repo="Comfy-Org/Wan-2.1", rev="ddc3310a3aea914622253a6ef0f14b114ef62f3d",
      file="split_files/vae/wan_2.1_vae.safetensors", folder="vae", size=253815318,
      sha256="2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b", license="Apache-2.0", mem_gb=16),
    M(key="sam2", title="Object selector (SAM 2.1)", info="Tap-to-select and tracking.", required=True,
      repo="Kijai/sam2-safetensors", rev="f885607d88bb3f9145efa49c3e3c50a9e5bf13eb",
      file="sam2.1_hiera_base_plus.safetensors", folder="sam2", size=323474320,
      sha256="eb4b5f725c8b68205aa05bbe6b27efc628b18b4b9c7b9bb8218991b86b9a4932", license="Apache-2.0", mem_gb=16),
    M(key="birefnet", title="Background remover (BiRefNet)", info="Accurate isolation of the reference object, fine edges included.", required=False,
      repo="ZhengPeng7/BiRefNet", rev="ee8863f3d5a45cee9a24359528309b5b8b8ced06",
      file="model.safetensors", folder="birefnet", size=444473596,
      sha256="9ab37426bf4de0567af6b5d21b16151357149139362e6e8992021b8ce356a154", license="MIT", mem_gb=16,
      extra=[("config.json", "c97ea21569daf66b205491a4635147dd3bc42c7c168b89d7d75b53f67ef548ae"),  # its model code, same commit
             ("BiRefNet_config.py", "e7b8c2a74f6cea6a59553d517f71d47f2c1d90e670a13416af17c25fe2f3dc52"),
             ("birefnet.py", "208771ae626f653d64128fbf2d6ac9f8e645c5cc5e286258a73ec3322bbfe5ef")]),
    M(key="sam2l", title="Object selector · precise (SAM 2.1 large)", info="Sharper selection on thin or detailed objects.", required=False,
      repo="Kijai/sam2-safetensors", rev="f885607d88bb3f9145efa49c3e3c50a9e5bf13eb",
      file="sam2.1_hiera_large.safetensors", folder="sam2", size=897893808,
      sha256="da2b64780d0226cf37773b88a050d6df64552971b4bf97a90d39728377309ebb", license="Apache-2.0", mem_gb=16),
]
BY_KEY = {m["key"]: m for m in CATALOG}


def path(key):
    m = BY_KEY[key]
    return ROOT / "models" / m["folder"] / m["file"].rsplit("/", 1)[-1]


def installed(key):
    return path(key).exists()


def missing_required():
    return [m["title"] for m in CATALOG if m["required"] and not installed(m["key"])]


def disk_free_gb():
    return shutil.disk_usage(ROOT if ROOT.exists() else ROOT.parent).free / 1e9


def ram_gb():
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


def fit(key, ram=None):
    """How a model suits this Mac: "ok", "slow" (fits, but tight: expect swapping) or "no" (below the minimum)."""
    m, ram = BY_KEY[key], round(ram_gb() if ram is None else ram)
    return "no" if ram < m["mem_gb"] else "slow" if ram < m.get("rec_gb", 0) else "ok"


def download(key):
    """Generator: yields (done_bytes, total_bytes). Resumes a .part file, checks sha256, then moves it into place."""
    m = BY_KEY[key]
    dest = path(key)
    if dest.exists(): return
    dest.parent.mkdir(parents=True, exist_ok=True)
    for name, digest in m.get("extra", []):  # small companion files (configs, model code): fetched whole, checked, before the weights
        req = urllib.request.Request(f"https://huggingface.co/{m['repo']}/resolve/{m['rev']}/{name}", headers={"User-Agent": "kinoswap"})
        body = urllib.request.urlopen(req, timeout=60).read()
        if hashlib.sha256(body).hexdigest() != digest: raise RuntimeError(f"{name} failed its checksum. Try again.")
        (dest.parent / name).write_bytes(body)
    part = dest.with_name(dest.name + ".part")
    done, sha = 0, hashlib.sha256()
    if part.exists():  # resume: hash what we already have
        with open(part, "rb") as f:
            while chunk := f.read(8 << 20): sha.update(chunk)
        done = part.stat().st_size
    need = (m["size"] - done) / 1e9
    if disk_free_gb() < need + 2: raise RuntimeError(f"Not enough disk space: needs {need:.1f} GB more, {disk_free_gb():.0f} GB free.")
    req = urllib.request.Request(f"https://huggingface.co/{m['repo']}/resolve/{m['rev']}/{m['file']}",
                                 headers={"User-Agent": "kinoswap", **({"Range": f"bytes={done}-"} if done else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        if done and r.status != 206: done, sha = 0, hashlib.sha256()  # server ignored the range: start over
        with open(part, "ab" if done else "wb") as f:
            while chunk := r.read(8 << 20):
                f.write(chunk); sha.update(chunk); done += len(chunk)
                yield done, m["size"]
    if sha.hexdigest() != m["sha256"]:
        part.unlink()
        raise RuntimeError("Downloaded file failed its checksum and was removed. Try again.")
    part.rename(dest)


def delete(key):
    path(key).unlink(missing_ok=True)
    for name, _ in BY_KEY[key].get("extra", []): (path(key).parent / name).unlink(missing_ok=True)


if __name__ == "__main__":  # self-check: catalog is well-formed
    for m in CATALOG:
        assert len(m["rev"]) == 40 and len(m["sha256"]) == 64 and m["license"], m["key"]
    print(f"{len(CATALOG)} models OK · {ram_gb():.0f} GB RAM · {disk_free_gb():.0f} GB free")

if __name__ == "__main__" and "--fit-test" in __import__("sys").argv:
    assert [fit("vace14", r) for r in (16, 24, 32, 64)] == ["no", "slow", "ok", "ok"]
    assert [fit("vace13", r) for r in (8, 16, 24)] == ["no", "slow", "ok"]
    assert fit("vae", 16) == "ok"
    print("fit OK")
