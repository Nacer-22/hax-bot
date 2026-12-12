#!/usr/bin/env python3
"""Self-hosted CPU image generation/editing API for HAX AI.

Runs open-source Diffusers models locally. No paid image API key is required.
Protect this API with HAX_IMAGE_SERVER_KEY and expose it only through a secure tunnel.
"""
import base64
import hmac
import io
import os
import threading
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from PIL import Image, ImageOps

APP_TITLE = "HAX Local Image Engine"
API_KEY = os.getenv("HAX_IMAGE_SERVER_KEY", "").strip()
GEN_MODEL = os.getenv("HAX_IMAGE_GENERATION_MODEL", "SG161222/Realistic_Vision_V5.1_noVAE").strip()
EDIT_MODEL = os.getenv("HAX_IMAGE_EDIT_MODEL", "timbrooks/instruct-pix2pix").strip()
CACHE_DIR = os.path.expanduser(os.getenv("HF_HOME", "~/.cache/huggingface"))
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_OUTPUT_BYTES = 20 * 1024 * 1024
DEVICE = "cpu"
MODEL_LOCK = threading.Lock()
GEN_PIPE = None
EDIT_PIPE = None

app = FastAPI(title=APP_TITLE, docs_url=None, redoc_url=None)


def authorize(header: Optional[str]) -> None:
    if not API_KEY:
        raise HTTPException(status_code=503, detail="HAX_IMAGE_SERVER_KEY is not configured.")
    supplied = (header or "")
    if not supplied.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required.")
    supplied = supplied[7:].strip()
    if not hmac.compare_digest(supplied, API_KEY):
        raise HTTPException(status_code=401, detail="Invalid token.")


def load_torch():
    try:
        import torch
        from diffusers import StableDiffusionPipeline, StableDiffusionInstructPix2PixPipeline
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Image model dependencies are unavailable: " + str(exc)[:300]
        ) from exc

    thread_count = max(1, min(10, int(os.getenv("IMAGE_TORCH_THREADS", "8"))))
    torch.set_num_threads(thread_count)
    if hasattr(torch, "set_num_interop_threads"):
        try:
            torch.set_num_interop_threads(max(1, min(4, thread_count // 2)))
        except RuntimeError:
            pass
    return torch, StableDiffusionPipeline, StableDiffusionInstructPix2PixPipeline


def get_generation_pipe():
    global GEN_PIPE
    if GEN_PIPE is None:
        torch, GenerationPipeline, _ = load_torch()
        pipe = GenerationPipeline.from_pretrained(
            GEN_MODEL,
            torch_dtype=torch.float32,
            cache_dir=CACHE_DIR,
            use_safetensors=True
        )
        pipe = pipe.to(DEVICE)
        pipe.enable_attention_slicing()
        GEN_PIPE = pipe
    return GEN_PIPE


def get_edit_pipe():
    global EDIT_PIPE
    if EDIT_PIPE is None:
        torch, _, EditPipeline = load_torch()
        pipe = EditPipeline.from_pretrained(
            EDIT_MODEL,
            torch_dtype=torch.float32,
            cache_dir=CACHE_DIR,
            use_safetensors=True
        )
        pipe = pipe.to(DEVICE)
        pipe.enable_attention_slicing()
        EDIT_PIPE = pipe
    return EDIT_PIPE


def dimensions(size: str):
    try:
        width, height = [int(part) for part in size.lower().split("x", 1)]
    except Exception:
        width, height = 512, 512
    width = max(256, min(1536, width))
    height = max(256, min(1536, height))
    scale = min(512 / max(width, height), 1.0)
    width = max(64, int(round((width * scale) / 8)) * 8)
    height = max(64, int(round((height * scale) / 8)) * 8)
    return width, height


def prepare_image(raw: bytes) -> Image.Image:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Input image must be under 15 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            source.verify()
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            scale = min(512 / max(image.size), 1.0)
            width = max(64, int(round(image.width * scale / 8)) * 8)
            height = max(64, int(round(image.height * scale / 8)) * 8)
            return image.resize((width, height), Image.Resampling.LANCZOS)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid image file: " + str(exc)[:180]) from exc


def encode_image(image: Image.Image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    raw = buffer.getvalue()
    if len(raw) > MAX_OUTPUT_BYTES:
        raise HTTPException(status_code=413, detail="Generated image exceeds 20 MB.")
    return base64.b64encode(raw).decode("ascii")


def response_for(image: Image.Image):
    return {"created": 0, "data": [{"b64_json": encode_image(image)}]}


@app.get("/health")
def health():
    return {
        "ok": True,
        "service": APP_TITLE,
        "device": DEVICE,
        "generation_model": GEN_MODEL,
        "edit_model": EDIT_MODEL,
        "generation_loaded": GEN_PIPE is not None,
        "edit_loaded": EDIT_PIPE is not None,
        "authentication_configured": bool(API_KEY)
    }


@app.post("/v1/images/generations")
def generate_image(
    prompt: str = Form(...),
    model: str = Form("local-sd15"),
    size: str = Form("1024x1024"),
    n: int = Form(1),
    authorization: Optional[str] = Header(default=None)
):
    authorize(authorization)
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt cannot be empty.")
    if n != 1:
        raise HTTPException(status_code=400, detail="This CPU profile creates one image per request.")
    width, height = dimensions(size)
    try:
        with MODEL_LOCK:
            pipe = get_generation_pipe()
            result = pipe(
                prompt=prompt,
                width=width,
                height=height,
                num_inference_steps=18,
                guidance_scale=7.0
            ).images[0]
        return response_for(result)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Image generation failed: " + str(exc)[:400]) from exc


@app.post("/v1/images/edits")
def edit_image(
    prompt: str = Form(...),
    model: str = Form("local-instruct-pix2pix"),
    size: str = Form("1024x1024"),
    n: int = Form(1),
    images: list[UploadFile] = File(..., alias="image[]"),
    authorization: Optional[str] = Header(default=None)
):
    authorize(authorization)
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Edit instruction cannot be empty.")
    if n != 1:
        raise HTTPException(status_code=400, detail="This CPU profile creates one edited image per request.")
    if not images:
        raise HTTPException(status_code=400, detail="At least one source image is required.")
    raw = images[0].file.read(MAX_UPLOAD_BYTES + 1)
    image = prepare_image(raw)
    try:
        with MODEL_LOCK:
            pipe = get_edit_pipe()
            result = pipe(
                prompt=prompt,
                image=image,
                num_inference_steps=14,
                guidance_scale=7.0,
                image_guidance_scale=1.5
            ).images[0]
        return response_for(result)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Image editing failed: " + str(exc)[:400]) from exc


if __name__ == "__main__":
    import uvicorn
    host = os.getenv("IMAGE_SERVER_HOST", "127.0.0.1")
    port = int(os.getenv("IMAGE_SERVER_PORT", "8008"))
    uvicorn.run(app, host=host, port=port, log_level="info")
