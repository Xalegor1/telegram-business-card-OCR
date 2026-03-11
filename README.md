# VizitochnikBot — Business Card Recognition Bot

A smart Telegram bot for automatically recognising and saving contact information from business cards using OCR and AI.

---

## ✨ Features

### 📸 Business Card Recognition
- OCR text recognition powered by **PaddleOCR** (Russian language support)
- AI-driven data extraction via **DeepSeek API** for structured output
- Smart OCR corrections — automatic fix for Latin/Cyrillic character confusion
- Fallback system using the **Natasha** library for improved name parsing
- Intelligent handling of Russian full names — splits into last name, first name, and patronymic

### 💾 Data Storage
- Excel file with automatic numbering and formatting
- Clickable links to business card photos directly inside Excel
- Structured data fields: full name, company, job title, phone numbers, email, website, address

### 🚀 Performance
- OCR caching — reprocessing identical photos is **2x faster**

### 🔒 Security
- API keys stored in `.env` — never hardcoded

### 🎨 User Interface
- Inline buttons for quick access to all features
- Interactive menu with navigation
- Progress indicators during processing
- Detailed contact statistics

---

## 📋 Bot Commands

### Main Commands
- `/start` — Launch the bot and open the main menu

All other features are accessible via inline buttons in the main menu.

---

## 🚀 Installation & Setup

### 1. Clone the repository
```bash
git clone <your-repo-url>
cd <your-repo-name>
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Create a `.env` file based on `.env.example`:
```bash
cp .env.example .env
```

Fill in your keys:
```
BOT_TOKEN=your_telegram_bot_token_here
DEEPSEEK_API_KEY=your_deepseek_api_key_here
```

### 4. Obtain API keys

**Telegram Bot Token**
1. Find `@BotFather` on Telegram
2. Send `/newbot` and follow the instructions
3. Copy the token into `.env`

**DeepSeek API Key**
1. Register at [platform.deepseek.com](https://platform.deepseek.com)
2. Create an API key in your dashboard
3. Copy the key into `.env`

### 5. Run the bot
```bash
python bot.py
```

---

## 📊 Project Structure

```
.
├── bot.py                  # Main bot file
├── config.py               # Configuration and .env loader
├── entity_extractor.py     # AI + Natasha fallback data extraction
├── cache_manager.py        # OCR cache management
├── duplicate_checker.py    # Duplicate contact detection
├── requirements.txt        # Python dependencies
├── .env                    # Environment variables (not in git)
├── .env.example            # Example configuration
├── .gitignore              # Git exclusions
├── contacts_v5.xlsx        # Contact database (auto-created)
├── photos/                 # Business card photo storage
└── ocr_cache/              # OCR results cache
```

---

## 🎯 How to Use

### 1. Send a business card
Simply send a photo of a business card to the bot. It will automatically:
- Recognise the text
- Extract contact details
- Check for duplicates
- Save to Excel

### 2. Use the menu
Use inline buttons to:
- View statistics
- Export data
- Check for duplicates
- Manage the cache

### 3. Export data
Press **"📋 Export"** to receive an Excel file containing:
- All contacts
- Clickable photo links
- Structured data fields

---

## 🔧 Tech Stack

| Technology | Purpose |
|---|---|
| aiogram 3.x | Telegram Bot API |
| PaddleOCR | Text recognition |
| DeepSeek API | AI-powered data extraction |
| Natasha | Russian language NLP |
| pandas + openpyxl | Excel file handling |
| python-dotenv | Environment variable management |

---

## 📄 License

MIT License

---

## 👨‍💻 Author

[Xalegor1](https://github.com/Xalegor1)
