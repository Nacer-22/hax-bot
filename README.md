# HAX TEAM AI Telegram Bot

## Stable Render deployment

This repository includes a Render Background Worker Blueprint (`render.yaml`). It uses long polling and a 1 GB persistent disk for conversation state and uploaded files.

### FadeHost setup

This bot uses Telegram long polling, so it does not need a web port or webhook.
On FadeHost, runtime files and conversation state are stored under
`/data/hax_workspace` automatically when `WORKDIR` is not set. You may also
set `WORKDIR=/data/hax_workspace` in the app's Environment Variables.

For a connected repository, select the `stable-render` branch, keep
`BOT_TOKEN` and `API_KEY` in Environment Variables, then deploy. The
`requirements.txt` file supplies the Python dependencies.

## Required environment variables

- `BOT_TOKEN`: a newly rotated Telegram bot token.
- `API_KEY`: a newly generated OpenRouter API key.
- `PROVIDER`: defaults to `openrouter`.
- `MODEL`: defaults to `deepseek/deepseek-chat-v3.1`.
- `WORKDIR`: optional. FadeHost defaults to `/data/hax_workspace`; the Render Blueprint sets `/var/data/hax_workspace`.

**Security:** an older Telegram bot token was embedded in public source history. If it is still valid, revoke it with BotFather and use a new token only in your host's masked Environment Variables. Never commit `.env` or real credentials.\n\n**Important command access:** `/cmd` intentionally retains its original unrestricted behavior. Any Telegram account that can message this bot can run shell commands in its workspace. This is not limited to the owner and one friend; restricting access with a user-ID allowlist is strongly recommended before using the bot publicly.

## Commands

- `/start`, `/help`, `/reset`, `/file`, `/close`, `/id`
- `/model MODEL_ID` and `/models` (`/models` shows the configured OpenRouter models that the API currently lists)
- `/ls`, `/cmd`, `/save`, `/get` (original behavior; `/cmd` is unrestricted)
- Send documents, photos, or text to chat with the AI.
