import os
from datetime import datetime, timedelta
import pytz
import re
import threading

from groq import Groq
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from telegram import Update
from telegram.ext import filters, MessageHandler, Application, CommandHandler, ContextTypes

# Configuration
BOT_TOKEN       = os.getenv("BOT_TOKEN")
GROQ_API_KEY    = os.getenv("GROQ_API_KEY")
SPREADSHEET_ID  = os.getenv("SPREADSHEET_ID")
TOKEN_JSON_PATH = os.getenv("TOKEN_JSON_PATH", "token.json")
WEBHOOK_URL     = os.getenv("WEBHOOK_URL")

# Groq Setup
client = Groq(api_key=GROQ_API_KEY)

# Google Sheets Setup
scopes  = ["https://www.googleapis.com/auth/spreadsheets"]
creds   = Credentials.from_authorized_user_file(TOKEN_JSON_PATH, scopes)
service = build("sheets", "v4", credentials=creds)
sheet   = service.spreadsheets()

# Thread Safety
sheet_lock = threading.Lock()


def getSheetID(sheetName: str) -> int | None:
    """
    Always fetch the sheet ID by hitting the API.
    Returns the sheetId if it exists, else None.
    """
    resp = service.spreadsheets().get(
        spreadsheetId=SPREADSHEET_ID,
        includeGridData=False
    ).execute()
    for sh in resp["sheets"]:
        props = sh["properties"]
        if props["title"] == sheetName:
            return props["sheetId"]
    return None

def ensureSheet(sheetName: str, templateName: str = "Template") -> int:
    sheetID = getSheetID(sheetName)
    if sheetID is None:
        templateID = getSheetID(templateName)
        if templateID is None:
            raise ValueError(f"Template sheet '{templateName}' not found.")
        with sheet_lock:
            # double-check after acquiring lock
            if getSheetID(sheetName) is None:
                duplicateSheet(templateID, sheetName)
        # fresh lookup, no cache to clear
        sheetID = getSheetID(sheetName)
    if sheetID is None:
        raise RuntimeError(f"Sheet '{sheetName}' not found even after duplication.")
    return sheetID

# Google Sheets Utilities
def getValues(sheetName: str, rangeName: str) -> list[list[str]]:
    rng = f"{sheetName}!{rangeName}"
    return sheet.values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=rng
    ).execute().get("values", [])

def updateValues(sheetName: str, rangeName: str, values: list[list[str]]):
    rng = f"{sheetName}!{rangeName}"
    return sheet.values().update(
        spreadsheetId=SPREADSHEET_ID,
        range=rng,
        valueInputOption="USER_ENTERED",
        body={"values": values}
    ).execute()

def insertRow(sheetID: int, rowNum: int):
    req = {
        "insertRange": {
            "range": {
                "sheetId": sheetID,
                "startRowIndex": rowNum - 1,
                "endRowIndex": rowNum
            },
            "shiftDimension": "ROWS"
        }
    }
    sheet.batchUpdate(spreadsheetId=SPREADSHEET_ID, body={"requests": req}).execute()

def duplicateSheet(sourceSheetId: int, destinationSheetName: str):
    req = {
        "duplicateSheet": {
            "sourceSheetId": sourceSheetId,
            "insertSheetIndex": 0,
            "newSheetName": destinationSheetName
        }
    }
    sheet.batchUpdate(spreadsheetId=SPREADSHEET_ID, body={"requests": req}).execute()

def getLastRow(sheetName: str, columnName: str) -> int:
    vals = getValues(sheetName, f"{columnName}:{columnName}")
    return len(vals)

# Date & Meal Helpers
def getInfoFromTime():
    sg = pytz.timezone("Asia/Singapore")
    now = datetime.now(sg)
    monday = now - timedelta(days=now.weekday())
    day = now.strftime("%A")

    if 5 <= now.hour < 11:
        meal = "Breakfast"
    elif 11 <= now.hour < 16:
        meal = "Lunch"
    elif 18 <= now.hour < 22:
        meal = "Dinner"
    else:
        meal = "Snack"

    return {
        "week": monday.strftime("%e %B %Y").strip(),
        "day": day,
        "meal": meal
    }

def get_columns_for_day(day: str) -> tuple[str, str, str] | None:
    mapping = {
        "Monday":    ("A","B","C"),
        "Tuesday":   ("D","E","F"),
        "Wednesday": ("G","H","I"),
        "Thursday":  ("J","K","L"),
        "Friday":    ("M","N","O"),
        "Saturday":  ("P","Q","R"),
        "Sunday":    ("S","T","U")
    }
    return mapping.get(day)

# Logging Logic
def nameSheet(userID: int) -> tuple[dict, str, int | None]:
    uid = str(userID)
    dateInfo = getInfoFromTime()
    sheetName = f"{uid}_{dateInfo['week']}"
    return dateInfo, sheetName, getSheetID(sheetName)

def addEntry(userID: int, meal: str, food: str, calories: int):
    dateInfo, sheetName, _ = nameSheet(userID)
    sheetID = ensureSheet(sheetName)
    cols = get_columns_for_day(dateInfo["day"])
    firstEmpty = getLastRow(sheetName, cols[1]) + 1
    if getLastRow(sheetName, cols[2]) == firstEmpty + 1:
        insertRow(sheetID, firstEmpty)
    rng = f"{cols[0]}{firstEmpty}:{cols[2]}{firstEmpty}"
    if meal.lower() == "default":
        meal = dateInfo["meal"]
    updateValues(sheetName, rng, [[meal, food, str(calories)]])

def getMealData(sheetName: str, rangeName: str) -> dict[str, list[tuple[str, str]]]:
    data = {"Breakfast": [], "Lunch": [], "Dinner": []}
    for m, item, cal in getValues(sheetName, rangeName):
        data.setdefault(m, []).append((item, cal))
    return data

def readSum(userID: int) -> str | bool:
    dateInfo, sheetName, sheetID = nameSheet(userID)
    if sheetID is None:
        return False
    cols = get_columns_for_day(dateInfo["day"])
    last = getLastRow(sheetName, cols[1])
    rng = f"{cols[0]}3:{cols[2]}{last}"
    updateValues(sheetName, rng, getValues(sheetName, rng))
    mealData = getMealData(sheetName, rng)
    total = 0
    lines = []
    for m, items in mealData.items():
        if items:
            lines.append(f"\n<i>{m}:</i>")
            for item, cal in items:
                lines.append(f" - {item}  {cal} kcal")
                total += int(cal)
    lines.append(f"\n<b>Total: {total} kcal</b>")
    return "\n".join(lines)

# Calorie Estimation
def checkMeal(text: str) -> tuple[str, str] | None:
    if ":" in text:
        meal, food = text.split(":", 1)
        return meal.strip(), food.strip()
    return None

def parse_calories(text: str) -> int:
    parts = text.split("####")
    candidate = parts[-1] if len(parts) > 1 else text
    m = re.search(r"(\d+)\s*calories", candidate, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m2 = re.search(r"\d+", text)
    if m2:
        return int(m2.group())
    return 0

def ask_groq(user_query: str) -> int:
    system = (
        "You are a helpful dietician. The user will provide either:\n"
        "- Generic food (e.g. 'chicken rice')\n"
        "- Specific quantity (e.g. '2 glasses of milk')\n\n"
        "Estimate total calories. If not food, reply '0 calories'.\n\n"
        "Think step by step, but only keep a minimum draft for each thinking step (5 words max)."
        " Return the answer after '####'."
    )
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system",  "content": system},
            {"role": "user",    "content": user_query},
        ]
    )
    return parse_calories(response.choices[0].message.content)

# Telegram Handlers
async def ls(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reply = readSum(update.effective_chat.id)
    if not reply:
        reply = "No data logged yet."
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=reply,
        parse_mode="HTML"
    )

async def log(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    parsed = checkMeal(text)
    meal = parsed[0] if parsed else "Default"
    food = parsed[1] if parsed else text
    calories = ask_groq(food)
    addEntry(update.effective_chat.id, meal.capitalize(), food.capitalize(), calories)
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=f"Logged: {food} — {calories} calories"
    )

# Webhook Setup
if __name__ == '__main__':
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler('list', ls))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, log))
    print("Starting webhook server...")
    app.run_webhook(
        listen="0.0.0.0",
        port=int(os.getenv("PORT", 8000)),
        webhook_url=WEBHOOK_URL
    )