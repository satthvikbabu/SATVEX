"""Local text-to-image generation with Stable Diffusion Turbo.

Runs on the CPU (no GPU needed) and is fully offline after a one-time model download (~2.6 GB)
into data\\models. Optional: installed by Install_Image_Generation.bat.
"""
import gc
import importlib.util
import logging
import os
import random
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from database import DATA_DIR, get_connection

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

log = logging.getLogger("satvex.imagegen")

MODEL_ID = "stabilityai/sd-turbo"
MODEL_DIR = Path(os.environ.get("SATVEX_MODEL_DIR") or (DATA_DIR / "models"))
IMAGE_DIR = DATA_DIR / "images"
REQUIRED = ("torch", "diffusers", "transformers", "PIL")

SIZES = {"Square 512": (512, 512), "Portrait 512x768": (512, 768),
         "Landscape 768x512": (768, 512), "Small 384 (fastest)": (384, 384)}
QUALITY = {"Fast (1 step)": 1, "Balanced (2 steps)": 2, "Detailed (4 steps)": 4}
STYLES = {
    "None": "",
    "Photo": "professional photograph, natural lighting, sharp focus, highly detailed",
    "Illustration": "digital illustration, clean lines, vibrant colors",
    "Watercolor": "watercolor painting, soft washes, paper texture",
    "Pencil sketch": "pencil sketch, graphite, hand-drawn, monochrome",
    "3D render": "3d render, soft studio lighting, detailed materials",
    "Pixel art": "pixel art, 16-bit, retro video game style",
    "Anime": "anime style, cel shading, expressive",
    "Minimal icon": "flat minimal icon, simple shapes, solid plain background",
}

NOT_INSTALLED = ("Image generation isn't installed yet.\n\n"
                 "1. Close SATVEX.\n2. Double-click **Install_Image_Generation.bat** in the SATVEX folder.\n"
                 "3. Start SATVEX again and open **Image Studio**.")

# Image references stored in chat messages: ![alt](satvex-image:FILENAME.png)
IMAGE_REF = re.compile(r"!\[[^\]]*\]\(satvex-image:([^)\s]+)\)")


class ImageGenError(Exception):
    """User-facing problem (message is safe to show)."""


class ImageGenCancelled(ImageGenError):
    pass


# --------------------------------------------------------------------------- availability
def missing_packages():
    return [name for name in REQUIRED if importlib.util.find_spec(name) is None]


def is_installed():
    return not missing_packages()


def model_downloaded():
    snapshots = MODEL_DIR / ("models--" + MODEL_ID.replace("/", "--")) / "snapshots"
    return snapshots.exists() and any((d / "model_index.json").exists() for d in snapshots.iterdir())


def is_busy():
    return _lock.locked()


# --------------------------------------------------------------------------- model
_pipe = None
_lock = threading.Lock()        # one generation at a time (RAM)
_load_lock = threading.Lock()


def _load(status=None):
    global _pipe
    status = status or (lambda _m: None)
    with _load_lock:
        if _pipe is not None:
            return _pipe
        import torch
        from diffusers import AutoPipelineForText2Image
        torch.set_num_threads(max(1, os.cpu_count() or 4))
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        status("Loading the image model..." if model_downloaded() else
               "Downloading the image model (about 2.6 GB, first time only - needs internet)...")
        try:
            pipe = AutoPipelineForText2Image.from_pretrained(
                MODEL_ID, torch_dtype=torch.float32, variant="fp16", use_safetensors=True,
                cache_dir=str(MODEL_DIR))
        except Exception as exc:
            log.exception("Model load failed")
            raise ImageGenError("Couldn't load the image model. The first run needs an internet connection to "
                                f"download it (~2.6 GB).\n\nDetails: {exc}") from None
        pipe.set_progress_bar_config(disable=True)
        _pipe = pipe
        return pipe


def unload():
    """Free the ~4-5 GB of RAM the model uses."""
    global _pipe
    with _load_lock:
        _pipe = None
    gc.collect()


def is_loaded():
    return _pipe is not None


def _make_generator(seed):
    import torch
    return torch.Generator("cpu").manual_seed(seed)


# --------------------------------------------------------------------------- generation
def build_prompt(prompt, style):
    suffix = STYLES.get(style or "None", "")
    return f"{prompt}, {suffix}" if suffix else prompt


def generate(prompt, style="None", size="Square 512", quality="Balanced (2 steps)", seed=None,
             progress=None, status=None, cancel=None):
    """Generate one image and save it. Returns the saved record dict.

    progress(step, total) and status(message) are called from this (worker) thread.
    """
    prompt = " ".join((prompt or "").split())
    if not prompt:
        raise ImageGenError("Describe the image you want first.")
    if not is_installed():
        raise ImageGenError(NOT_INSTALLED)
    width, height = SIZES.get(size, SIZES["Square 512"])
    steps = QUALITY.get(quality, 2)
    status = status or (lambda _m: None)
    if not _lock.acquire(blocking=False):
        raise ImageGenError("Another image is being generated right now. Wait for it to finish.")
    try:
        pipe = _load(status)
        if cancel is not None and cancel.is_set():
            raise ImageGenCancelled("Image generation stopped.")
        seed = int(seed) if seed not in (None, "") else random.randint(0, 2**31 - 1)

        def on_step(p, step, _timestep, kwargs):
            if progress:
                progress(step + 1, steps)
            if step + 1 >= steps:
                status("Finishing the image...")
            if cancel is not None and cancel.is_set():
                p._interrupt = True
            return kwargs

        status("Generating...")
        started = time.time()
        result = pipe(prompt=build_prompt(prompt, style), num_inference_steps=steps, guidance_scale=0.0,
                      width=width, height=height, generator=_make_generator(seed), callback_on_step_end=on_step)
        if cancel is not None and cancel.is_set():
            raise ImageGenCancelled("Image generation stopped.")
        seconds = time.time() - started
        path = save_image(result.images[0], prompt, seed)
        image_id = record_image(prompt, style, path.name, width, height, steps, seed, seconds)
        log.info("Generated %s in %.1fs (%sx%s, %s steps)", path.name, seconds, width, height, steps)
        return get_image(image_id)
    finally:
        _lock.release()


def save_image(image, prompt, seed):
    from PIL.PngImagePlugin import PngInfo
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", prompt.lower()).strip("-")[:40].strip("-") or "image"
    path = IMAGE_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_{slug}.png"
    n = 1
    while path.exists():
        path = path.with_name(f"{path.stem}_{n}.png")
        n += 1
    meta = PngInfo()
    meta.add_text("prompt", prompt)
    meta.add_text("seed", str(seed))
    meta.add_text("software", f"SATVEX ({MODEL_ID})")
    image.save(path, pnginfo=meta)
    return path


# --------------------------------------------------------------------------- gallery storage
_COLUMNS = "id,prompt,style,filename,width,height,steps,seed,seconds,created_at"


def _row(r):
    if r is None:
        return None
    d = dict(r)
    d["path"] = IMAGE_DIR / d["filename"]
    return d


def record_image(prompt, style, filename, width, height, steps, seed, seconds):
    with get_connection() as c:
        cur = c.execute("INSERT INTO images(prompt,style,filename,width,height,steps,seed,seconds) VALUES(?,?,?,?,?,?,?,?)",
                        (prompt, style, filename, width, height, steps, seed, round(seconds, 1)))
        return cur.lastrowid


def get_image(image_id):
    with get_connection() as c:
        return _row(c.execute(f"SELECT {_COLUMNS} FROM images WHERE id=?", (image_id,)).fetchone())


def list_images(limit=60):
    with get_connection() as c:
        return [_row(r) for r in c.execute(f"SELECT {_COLUMNS} FROM images ORDER BY id DESC LIMIT ?", (limit,))]


def delete_image(image_id):
    item = get_image(image_id)
    if not item:
        return
    try:
        Path(item["path"]).unlink(missing_ok=True)
    except OSError:
        log.warning("Couldn't delete %s", item["path"])
    with get_connection() as c:
        c.execute("DELETE FROM images WHERE id=?", (image_id,))


def image_ref(record, alt=None):
    alt = (alt or record["prompt"]).replace("]", ")").replace("[", "(")
    return f"![{alt}](satvex-image:{record['filename']})"


def resolve_ref(filename):
    path = IMAGE_DIR / Path(filename).name  # never leave the images folder
    return path if path.exists() else None
