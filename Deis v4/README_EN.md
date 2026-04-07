# D.E.I.S — Digital Enhanced Intelligence System

> Local AI assistant for Windows with voice, persistent memory, and full PC control.

![Python](https://img.shields.io/badge/Python-3.9+-blue?logo=python)
![Windows](https://img.shields.io/badge/Windows-10%2F11-blue?logo=windows)
![License](https://img.shields.io/badge/License-MIT-green)
![Status](https://img.shields.io/badge/Status-In%20development-orange)

---

## What is DEIS?

DEIS is an AI assistant that runs **entirely on your PC** and lets you control your computer using natural language. Talk to it by voice, ask it to open apps, search the web, control Spotify, take screenshots, and much more.

---

## Features

- **Two-way voice** — press F9 to talk, DEIS responds with voice (Edge TTS, Mexican Spanish)
- **Persistent memory** — remembers conversations and personal data between sessions (SQLite)
- **Multiple simultaneous actions** — open apps, type, click, all at once
- **Spotify control** — search songs, pause, next, volume
- **Smart YouTube** — search or open the first result directly
- **Screen control** — sees what's on your screen, can click and type
- **Image attachments** — paste images with Ctrl+V or drag files
- **Opera GX as default browser**
- **Glassmorphism UI** with purple/pink accents
- **Auto-start on Windows boot** (no CMD window)
- **Encrypted API Keys** — your keys are never stored in plain text

---

## Requirements

- Windows 10/11
- Python 3.9 or higher → [download](https://python.org)
- Free Groq account → [console.groq.com](https://console.groq.com)
- Free Cerebras account → [cloud.cerebras.ai](https://cloud.cerebras.ai)

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/your-username/deis.git
cd deis
```

### 2. Install dependencies

Right-click `instalar_deis.bat` → **Run as administrator**

Or manually:
```bash
pip install groq pillow pyautogui flask flask-cors psutil edge-tts speechrecognition pygetwindow pyperclip cryptography
```

### 3. Get your API Keys (both free)

| API | Used for | Link |
|-----|----------|------|
| **Cerebras** | Main chat (very fast) | [cloud.cerebras.ai](https://cloud.cerebras.ai) |
| **Groq** | Voice (Whisper STT) and vision | [console.groq.com](https://console.groq.com) |

Both are **completely free** with generous limits for personal use.

### 4. Start DEIS

Double-click `deis_start.vbs` or from terminal:
```bash
python deis_agent.py
```

**First time only**, DEIS will ask for:
1. Your Cerebras API Key
2. Your Groq API Key
3. A password of your choice (only you know it)

Your keys are **encrypted on your PC**. Nobody else can see them.

### 5. Open the interface

Open `deis_ui.html` in your browser.

---

## How to use it

| Action | How |
|--------|-----|
| Send message | Type + Enter |
| Activate microphone | F9 (or VOZ button) |
| Stop recording and send | F9 again |
| Take screenshot | 📸 button |
| Paste image | Ctrl+V anywhere |
| Attach image | Drag to right panel |
| View past conversations | Left panel → Conversations |
| New conversation | 🗑 button |

---

## Usage examples

```
"Open Spotify and play the first Bad Bunny song"
"Search today's weather on Google"
"Play Bohemian Rhapsody on YouTube"
"Open Notepad and write a to-do list"
"How's my CPU and RAM?"
"Take a screenshot and tell me what you see"
"Remember that my name is John"
```

---

## API Key Security

DEIS protects your keys with **AES-256 + PBKDF2-SHA256 (480,000 iterations)**.

- Keys are encrypted with your password on first setup
- On subsequent startups you only need your password
- The `.enc` file is useless without your password
- None of this gets uploaded to GitHub (see `.gitignore`)

To reset your password or change keys:
```bash
python deis_agent.py --reset-keys
```

---

## Project structure

```
deis/
├── deis_agent.py        # Flask server + agent logic
├── deis_ui.html         # Web interface
├── instalar_deis.bat    # Dependency installer
├── deis_start.vbs       # Silent launcher
├── .gitignore
├── README.md            # Spanish
├── README_EN.md         # English (you are here)
└── deis_data/           # generated locally, NOT uploaded to GitHub
    ├── memory.db        # Your history and memories
    ├── .deis_keys.enc   # Your encrypted keys
    └── .deis_salt       # Cryptographic salt
```

---

## Models used

| Use | Model |
|-----|-------|
| Text | `llama3.1-8b` (Cerebras) |
| Vision | `meta-llama/llama-4-scout-17b-16e-instruct` (Groq) |
| TTS Voice | `es-MX-DaliaNeural` (Edge TTS, free) |
| STT | Whisper via Groq |

---

## Contributing

Contributions are welcome! To improve DEIS:

1. Fork the repository
2. Create a branch: `git checkout -b feature/my-improvement`
3. Make your changes and commit: `git commit -m "Add X feature"`
4. Push to your branch: `git push origin feature/my-improvement`
5. Open a Pull Request

### Ideas for contributions
- Support for other browsers
- New agent actions
- macOS/Linux support
- More TTS voices
- Integration with other APIs

---

## FAQ

**Is it free?**
Yes. Both Cerebras and Groq have free plans more than sufficient for personal use.

**Do my conversations go to the cloud?**
Your keys and history are stored locally. Requests to the AI model do travel to Cerebras/Groq servers (same as ChatGPT).

**Does it work on Mac or Linux?**
Currently optimized for Windows. Some features like `pyautogui` may work on other systems but it hasn't been tested.

**I forgot my password**
```bash
python deis_agent.py --reset-keys
```
Then set up new keys and password on the next startup.

---

## License

MIT — use it, modify it, share it.
