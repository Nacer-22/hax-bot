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
- `ADMIN_IDS`: comma-separated numeric Telegram user IDs not required; these commands retain the original behavior.
- `PROVIDER`: defaults to `openrouter`.
- `MODEL`: defaults to `deepseek/deepseek-chat-v3.1`.
- `WORKDIR`: optional. FadeHost defaults to `/data/hax_workspace`; the Render Blueprint sets `/var/data/hax_workspace`.

**Security:** the Telegram bot token was embedded in the old public source and remains in Git history. Revoke it with BotFather and use the replacement only in Render Environment. The current source reads `API_KEY` from the environment; reuse your OpenRouter key only if it has never been exposed. Never commit `.env` or real credentials.

## Commands

- `/start`, `/help`, `/reset`, `/file`, `/close`, `/id`
- `/model MODEL_ID` and `/models` (administrator only; `/models` offers three currently listed OpenRouter models)
- `/ls`, `/cmd`, `/save`, `/get` (original command behavior; unrestricted)
- Send documents, photos, or text to chat with the AI.
