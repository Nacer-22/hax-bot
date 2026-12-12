# HAX Local Image Engine (No paid image API)

This companion service runs open-source image models on your own VPS. It does not use Groq to render pixels and does not need a paid image-generation API key.

## Models used

- Text-to-image: `runwayml/stable-diffusion-v1-5`
- Instruction-based editing: `timbrooks/instruct-pix2pix`

The service uses CPU inference. On a CPU-only VPS this is slow; the first request downloads the model weights into the Hugging Face cache. Keep this service on the user's larger VPS, not the small FadeHost bot container.

## Install on the VPS

Use a dedicated virtual environment and the CPU-only PyTorch wheel selected from https://pytorch.org/get-started/locally/ . Then install `requirements-image-server.txt`. For example:

```bash
mkdir -p ~/hax-image-engine
cd ~/hax-image-engine
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
# Choose the Linux / Pip / Python / CPU command from the official PyTorch selector first.
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
curl -fsSL https://raw.githubusercontent.com/Nacer-22/hax-bot/main/image_server.py -o image_server.py
curl -fsSL https://raw.githubusercontent.com/Nacer-22/hax-bot/main/requirements-image-server.txt -o requirements-image-server.txt
python -m pip install -r requirements-image-server.txt
```

Set a long random secret as `HAX_IMAGE_SERVER_KEY`. Do not publish it or commit it to GitHub. You can also set:

- `HF_HOME=$HOME/hax-image-model-cache`
- `IMAGE_TORCH_THREADS=8`
- `IMAGE_SERVER_HOST=127.0.0.1`
- `IMAGE_SERVER_PORT=8008`

Start the service:

```bash
export HAX_IMAGE_SERVER_KEY='YOUR_PRIVATE_RANDOM_SECRET'
export HF_HOME="$HOME/hax-image-model-cache"
export IMAGE_TORCH_THREADS=8
python image_server.py
```

The server listens on localhost by default. Keep it private and expose it to FadeHost only through an authenticated Cloudflare Tunnel or another private tunnel. Do not bind it to 0.0.0.0 without a firewall and TLS.

## Configure HAX on FadeHost

Set these variables in the bot service to make your HAX-connected image endpoint the primary engine:

- `IMAGE_API_BASE_URL=https://YOUR-TUNNEL-HOST/v1`
- `IMAGE_API_KEY` = the same secret as `HAX_IMAGE_SERVER_KEY`
- `IMAGE_MODEL=local-sd15`
- `HAX_IMAGE_PROVIDER=auto` (optional; `auto` and `local` try the HAX endpoint first, while `cloudflare` tries Cloudflare first)

Keep `CF_ACCOUNT_ID` and `CF_API_TOKEN` configured to retain Cloudflare as an automatic fallback. When the HAX endpoint fails, the bot attempts the configured fallback instead of stopping immediately. For requests containing multiple reference images, the bundled InstructPix2Pix server is skipped because it currently consumes only the first image; Cloudflare is used when configured so no reference images are silently discarded.

Keep the existing Telegram and Groq variables unchanged. Restart the image server and then Redeploy HAX.

## Image provider priority

The HAX orchestration prefers the configured `IMAGE_API_*` endpoint in `auto` mode. Cloudflare Workers AI is the fallback when its account ID and token are configured. This preference selects which endpoint HAX calls; it does not retrain the Qwen text model or remove limits imposed by the image models and hosting providers.

## Limitations

The local models are pretrained weights; this does not retrain or change the Qwen language model. CPU generation/editing is much slower than GPU inference. Stable Diffusion 1.5 is a general 512-pixel model and InstructPix2Pix performs general instruction-guided edits, not pixel-perfect Photoshop masks. The server loads models on first use and caches them locally. Review model licenses before commercial use.
