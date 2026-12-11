# HAX TEAM AI Telegram Bot

## Stable Render deployment

This repository includes a Render Background Worker Blueprint (`render.yaml`). It uses long polling and a 1 GB persistent disk for conversation state and uploaded files.

### Required environment variables

- `BOT_TOKEN`: a newly rotated Telegram bot token.
- `API_KEY`: a newly generated OpenRouter API key.
- `ADMIN_IDS`: comma-separated numeric Telegram user IDs not required; these commands retain the original behavior.
- `PROVIDER`: defaults to `openrouter`.
- `MODEL`: defaults to `deepseek/deepseek-chat-v3.1`.
- `WORKDIR`: set by the Render Blueprint to `/var/data/hax_workspace`.

**Security:** the Telegram bot token was embedded in the old public source and remains in Git history. Revoke it with BotFather and use the replacement only in Render Environment. The current source reads `API_KEY` from the environment; reuse your OpenRouter key only if it has never been exposed. Never commit `.env` or real credentials.

## Commands

- `/start`, `/help`, `/reset`, `/file`, `/close`, `/id`
- `/model MODEL_ID` and `/models` (administrator only; `/models` offers three currently listed OpenRouter models)
- `/ls`, `/cmd`, `/save`, `/get` (original command behavior; unrestricted)
- Send documents, photos, or text to chat with the AI.
