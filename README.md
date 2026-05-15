# Calories Tracker Bot

A Telegram bot that logs meals and estimates calorie intake using an LLM, persisting data to Google Sheets with automatic weekly sheet creation.

## How it works

Send any natural-language meal description to the bot and it will:
1. Pass the description to a Groq LLM (Llama 3) to estimate calories
2. Log the meal, calorie count, and timestamp to a Google Sheet
3. Reply with the food item and estimated calorie count

Send `/list` at any time to see a breakdown of everything logged today and your running total.

You can also prefix a message with a meal type to override the auto-detected meal:
```
Lunch: chicken rice and soup
```
Otherwise the meal type (Breakfast / Lunch / Dinner / Snack) is inferred from the time of day.

## Setup

### Prerequisites
- Python 3.13+
- A Telegram bot token (from [@BotFather](https://t.me/botfather))
- A [Groq API key](https://console.groq.com/)
- A Google Cloud project with the Sheets API enabled
- A Google Spreadsheet with a sheet tab named `Template`

### Installation

```bash
git clone https://github.com/wangcong94/calories-bot.git
cd calories-bot
pip install -r requirements.txt
```

### Configuration

Copy the example credential files and fill in your own values:

```bash
cp credentials.json.example credentials.json
cp token.json.example token.json
```

To generate `token.json`, follow the [Google OAuth quickstart](https://developers.google.com/sheets/api/quickstart/python) to authorise your app for Sheets access.

Set the following environment variables (or use a `.env` file):

| Variable | Description |
|---|---|
| `BOT_TOKEN` | Telegram bot token from BotFather |
| `GROQ_API_KEY` | Groq API key |
| `SPREADSHEET_ID` | ID of your Google Sheet (from the URL) |
| `TOKEN_JSON_PATH` | Path to `token.json` (defaults to `token.json`) |
| `WEBHOOK_URL` | Public HTTPS URL the bot listens on |
| `PORT` | Port for the webhook server (defaults to `8000`) |

### Running

```bash
python main.py
```

The bot runs via webhook, so it needs to be reachable at a public HTTPS URL. For local testing, you can use [ngrok](https://ngrok.com/) to expose a local port.

## Tech Stack

- **[python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot)** — webhook handling and command dispatch
- **[Groq API](https://console.groq.com/)** (Llama 3.3 70B) — calorie estimation from free-text descriptions
- **Google Sheets API** — persistent meal log with automatic weekly tabs
- **pytz** — Singapore timezone handling

## Deployment

The repo includes a GitHub Actions workflow (`.github/workflows/main_caloriesbot.yml`) for deploying to Azure App Service. Configure the following secrets in your GitHub repository settings:

- `AZUREAPPSERVICE_CLIENTID_*`
- `AZUREAPPSERVICE_TENANTID_*`
- `AZUREAPPSERVICE_SUBSCRIPTIONID_*`
