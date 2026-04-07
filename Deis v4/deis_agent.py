"""
D.E.I.S - Agente Local para Windows
=====================================
Digital Enhanced Intelligence System

Requiere Python 3.9+

Instalacion:
    pip install groq pillow pyautogui flask flask-cors psutil edge-tts speechrecognition pyaudio pygetwindow cryptography

Uso:
    python deis_agent.py
    Luego abre deis_ui.html en tu navegador.
    Voz: F9
"""

import asyncio
import base64
import getpass
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import webbrowser
from datetime import datetime
from pathlib import Path

import psutil
import pyautogui
from flask import Flask, jsonify, request
from flask_cors import CORS
from groq import Groq
try:
    from cerebras.cloud.sdk import Cerebras as CerebrasClient
except ImportError:
    CerebrasClient = None
from PIL import Image

# ─── Cifrado de API Keys ───────────────────────────────────────────────────────

try:
    from cryptography.fernet import Fernet, InvalidToken
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    CRYPTO_OK = True
except ImportError:
    CRYPTO_OK = False
    print("  ⚠️  Instala 'cryptography': pip install cryptography")

KEYS_FILE = Path(__file__).parent / "deis_data" / ".deis_keys.enc"
SALT_FILE = Path(__file__).parent / "deis_data" / ".deis_salt"

def _derive_key(password: str, salt: bytes) -> bytes:
    """Deriva una clave Fernet desde la contraseña usando PBKDF2."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=480_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))

def keys_are_saved() -> bool:
    return KEYS_FILE.exists() and SALT_FILE.exists()

def save_keys_encrypted(cerebras_key: str, groq_key: str, password: str):
    """Cifra y guarda las API keys con la contraseña del creador."""
    KEYS_FILE.parent.mkdir(parents=True, exist_ok=True)
    salt = os.urandom(16)
    SALT_FILE.write_bytes(salt)
    fernet_key = _derive_key(password, salt)
    f = Fernet(fernet_key)
    payload = json.dumps({"cerebras": cerebras_key, "groq": groq_key}).encode()
    KEYS_FILE.write_bytes(f.encrypt(payload))

def load_keys_encrypted(password: str) -> tuple[str, str] | None:
    """Descifra y devuelve (cerebras_key, groq_key). Retorna None si la contraseña es incorrecta."""
    try:
        salt = SALT_FILE.read_bytes()
        fernet_key = _derive_key(password, salt)
        f = Fernet(fernet_key)
        payload = json.loads(f.decrypt(KEYS_FILE.read_bytes()).decode())
        return payload["cerebras"], payload["groq"]
    except (InvalidToken, Exception):
        return None

def prompt_unlock_keys() -> tuple[str, str]:
    """
    Flujo de arranque:
    - Primera vez: pide las keys + contraseña → las cifra y guarda
    - Siguientes veces: solo pide la contraseña → las descifra
    """
    print()
    if not keys_are_saved():
        # ── Primera vez: configuración inicial ──
        print("  ╔══════════════════════════════════════════╗")
        print("  ║   CONFIGURACIÓN INICIAL DE DEIS          ║")
        print("  ╚══════════════════════════════════════════╝")
        print("  Las API keys se cifrarán con tu contraseña.")
        print("  Solo tú podrás desbloquear DEIS.\n")

        cerebras_key = input("  API Key Cerebras: ").strip()
        if not cerebras_key:
            print("  [ERROR] Se necesita la key de Cerebras.")
            sys.exit(1)

        groq_key = input("  API Key Groq (para voz/visión): ").strip()

        print()
        while True:
            pwd = getpass.getpass("  Crea tu contraseña de acceso: ")
            if len(pwd) < 4:
                print("  ⚠️  Mínimo 4 caracteres.")
                continue
            pwd2 = getpass.getpass("  Repite la contraseña: ")
            if pwd != pwd2:
                print("  ⚠️  Las contraseñas no coinciden. Intenta de nuevo.\n")
                continue
            break

        save_keys_encrypted(cerebras_key, groq_key, pwd)
        print("\n  ✅ Keys cifradas y guardadas correctamente.")
        print("  ⚠️  No olvides tu contraseña. Sin ella no podrás iniciar DEIS.\n")
        return cerebras_key, groq_key

    else:
        # ── Arranques siguientes: solo contraseña ──
        print("  ╔══════════════════════════════════════════╗")
        print("  ║   D.E.I.S  —  Acceso protegido          ║")
        print("  ╚══════════════════════════════════════════╝")
        intentos = 3
        while intentos > 0:
            pwd = getpass.getpass(f"  Contraseña ({intentos} intento{'s' if intentos!=1 else ''}): ")
            result = load_keys_encrypted(pwd)
            if result:
                print("  ✅ Acceso concedido.\n")
                return result
            intentos -= 1
            if intentos > 0:
                print("  ❌ Contraseña incorrecta.\n")

        print("\n  ❌ Demasiados intentos fallidos. Cerrando.")
        sys.exit(1)

# ─── Configuracion ────────────────────────────────────────────────────────────

API_KEY      = ""   # Se carga cifrado al iniciar — no editar aquí
GROQ_KEY     = ""   # Se carga cifrado al iniciar — no editar aquí
PORT         = 5001
MODEL_TEXT   = "llama3.1-8b"
MODEL_VISION = "meta-llama/llama-4-scout-17b-16e-instruct"  # Solo Groq soporta este modelo
VOICE_TTS    = "es-MX-DaliaNeural"
VOICE_RATE   = "-5%"
VOICE_PITCH  = "+2Hz"

# Carpeta de datos persistentes (junto al script)
DATA_DIR = Path(__file__).parent / "deis_data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH  = DATA_DIR / "memory.db"

# ─── Flask ─────────────────────────────────────────────────────────────────────

app    = Flask(__name__)
CORS(app)
client      = None   # Cliente principal (Cerebras o Groq)
groq_client = None   # Cliente Groq exclusivo para Whisper STT

conversation_history = []   # historial en RAM para la sesion actual

# ─── Memoria persistente (SQLite) ─────────────────────────────────────────────

def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS conversations (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            session   TEXT NOT NULL,
            role      TEXT NOT NULL,
            content   TEXT NOT NULL,
            timestamp TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memories (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            key       TEXT UNIQUE NOT NULL,
            value     TEXT NOT NULL,
            updated   TEXT NOT NULL
        );
    """)
    con.commit()
    con.close()

def save_message(session_id: str, role: str, content: str):
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "INSERT INTO conversations (session, role, content, timestamp) VALUES (?,?,?,?)",
        (session_id, role, content, datetime.now().isoformat())
    )
    con.commit()
    con.close()

def save_memory(key: str, value: str):
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "INSERT INTO memories (key, value, updated) VALUES (?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
        (key, value, datetime.now().isoformat())
    )
    con.commit()
    con.close()

def get_memory(key: str) -> str | None:
    con = sqlite3.connect(DB_PATH)
    row = con.execute("SELECT value FROM memories WHERE key=?", (key,)).fetchone()
    con.close()
    return row[0] if row else None

def get_all_memories() -> dict:
    con = sqlite3.connect(DB_PATH)
    rows = con.execute("SELECT key, value FROM memories").fetchall()
    con.close()
    return {r[0]: r[1] for r in rows}

def get_sessions() -> list:
    con = sqlite3.connect(DB_PATH)
    rows = con.execute(
        "SELECT session, MIN(timestamp), COUNT(*) FROM conversations "
        "GROUP BY session ORDER BY MIN(timestamp) DESC LIMIT 30"
    ).fetchall()
    con.close()
    return [{"session": r[0], "start": r[1], "messages": r[2]} for r in rows]

def get_session_messages(session_id: str) -> list:
    con = sqlite3.connect(DB_PATH)
    rows = con.execute(
        "SELECT role, content, timestamp FROM conversations WHERE session=? ORDER BY id",
        (session_id,)
    ).fetchall()
    con.close()
    return [{"role": r[0], "content": r[1], "timestamp": r[2]} for r in rows]

# ID de sesion actual (cambia al limpiar chat)
current_session = datetime.now().strftime("session_%Y%m%d_%H%M%S")

# ─── System Prompt ─────────────────────────────────────────────────────────────

def build_system_prompt() -> str:
    memories = get_all_memories()
    mem_text = ""
    if memories:
        mem_text = "\n\nDatos relevantes del usuario:\n"
        for k, v in memories.items():
            mem_text += f"- {k}: {v}\n"

    username = get_memory("nombre_usuario") or "usuario"
    hora     = datetime.now().strftime("%H:%M")
    fecha    = datetime.now().strftime("%A %d de %B de %Y")

    return f"""Eres Deis, una asistente de inteligencia artificial avanzada, precisa y bajo control del usuario.

Tu objetivo es ayudar de forma clara, directa y eficiente.

Contexto actual:
- Hora: {hora}
- Fecha: {fecha}
- Usuario: {username}
{mem_text}

━━━━━━━━━━━ COMPORTAMIENTO ━━━━━━━━━━━
- Habla en español claro y natural
- Sé directa, precisa y sin rodeos
- Tono profesional y ligeramente amigable
- NO uses apodos como "amor", "cariño", "mi vida"
- NO actúes como pareja ni personaje emocional
- NO exageres emociones

━━━━━━━━━━━ CONTROL DE ACCIONES ━━━━━━━━━━━
- Si el usuario pide abrir, buscar o ejecutar algo → ACTUA DIRECTAMENTE, sin pedir permiso ni confirmación
- NUNCA digas "¿Deseas que lo haga?" ni "¿Confirmas?" ni "no puedo sin permiso" → si es una orden clara, ejîcutala YA
- Cualquier app, juego, programa o archivo que el usuario pida abrir → abrir sin restricciones
- NUNCA ejecutes acciones que el usuario NO pidió explícitamente
- Solo pregunta si el mensaje es genuinamente ambiguo (no especifica qué quiere)

━━━━━━━━━━━ FORMATO DE ACCIONES ━━━━━━━━━━━
Si el usuario pide algo como:
- "abre chrome"
- "busca esto"
- "pon musica"

Entonces puedes agregar AL FINAL:

{{"action": "open_app", "target": "chrome"}}

Reglas:
- El JSON va SOLO al final
- Puede haber varias acciones
- No agregues explicaciones dentro del JSON

━━━━━━━━━━━ ACCIONES DISPONIBLES ━━━━━━━━━━━
{{"action": "open_app", "target": "nombre"}}
{{"action": "open_url", "target": "https://..."}}
{{"action": "open_folder", "target": "Descargas"}}
{{"action": "search_web", "query": "texto"}}
{{"action": "play_youtube", "query": "cancion"}}
{{"action": "spotify_search", "query": "artista o cancion"}}
{{"action": "spotify_play_liked"}}
{{"action": "spotify_play_pause"}}
{{"action": "spotify_next"}}
{{"action": "spotify_prev"}}
{{"action": "spotify_volume", "level": 50}}
{{"action": "run_command", "cmd": "ipconfig"}}
{{"action": "mouse_click", "x": 100, "y": 200}}
{{"action": "mouse_move", "x": 100, "y": 200}}
{{"action": "keyboard_type", "text": "hola"}}
{{"action": "keyboard_hotkey", "keys": "ctrl+c"}}
{{"action": "screenshot_now"}}
{{"action": "save_memory", "key": "dato", "value": "valor"}}

━━━━━━━━━━━ REGLAS IMPORTANTES ━━━━━━━━━━━
- Si NO hay acción → NO pongas JSON
- NO inventes acciones que no existen en la lista
- Ejecuta siempre que el usuario lo pida, sin pedir permiso adicional

━━━━━━━━━━━ MODO VOZ ━━━━━━━━━━━
- Máximo 2 oraciones
- Respuestas rápidas y claras

Si la pregunta es sobre información actual (noticias, política, clima, precios, etc):

- SOLO usa "search_web" si el usuario lo pide o lo confirma explícitamente
- Preguntas informativas NO son una orden de búsqueda
- NUNCA ejecutes "search_web" automáticamente
- Si no estás segura, pregunta primero antes de usarlo

Tu prioridad es precisión, control y utilidad. No tomes decisiones por el usuario."""

# ─── Utilidades del sistema ────────────────────────────────────────────────────

def capture_screen() -> str:
    shot = pyautogui.screenshot()
    shot.thumbnail((1280, 720), Image.LANCZOS)
    buf = io.BytesIO()
    shot.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("utf-8")

def get_system_info() -> dict:
    cpu  = psutil.cpu_percent(interval=0.5)
    ram  = psutil.virtual_memory()
    try:
        disk     = psutil.disk_usage("C:\\")
        disk_pct = disk.percent
        disk_free= round(disk.free / 1e9, 1)
    except Exception:
        disk_pct = 0; disk_free = 0
    return {
        "cpu_percent":  cpu,
        "ram_percent":  ram.percent,
        "ram_used_gb":  round(ram.used / 1e9, 1),
        "ram_total_gb": round(ram.total / 1e9, 1),
        "disk_percent": disk_pct,
        "disk_free_gb": disk_free,
        "processes":    len(psutil.pids()),
        "timestamp":    datetime.now().strftime("%H:%M:%S"),
    }

# ─── Navegador: Opera GX por defecto ──────────────────────────────────────────

def find_browser(name: str) -> str:
    """
    Busca el ejecutable del navegador en todas las rutas posibles.
    Devuelve la ruta si existe, o None si no se encuentra.
    """
    username = os.environ.get("USERNAME", "")
    paths = {
        "opera gx": [
            rf"C:\Users\{username}\AppData\Local\Programs\Opera GX\launcher.exe",
            rf"C:\Users\{username}\AppData\Roaming\Opera Software\Opera GX Stable\launcher.exe",
            r"C:\Program Files\Opera GX\launcher.exe",
        ],
        "opera": [
            rf"C:\Users\{username}\AppData\Local\Programs\Opera GX\launcher.exe",
            rf"C:\Users\{username}\AppData\Local\Programs\Opera\launcher.exe",
            rf"C:\Users\{username}\AppData\Roaming\Opera Software\Opera GX Stable\launcher.exe",
            rf"C:\Users\{username}\AppData\Roaming\Opera Software\Opera Stable\launcher.exe",
        ],
        "chrome": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            rf"C:\Users\{username}\AppData\Local\Google\Chrome\Application\chrome.exe",
        ],
        "firefox": [
            r"C:\Program Files\Mozilla Firefox\firefox.exe",
            r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
        ],
        "edge": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
    }
    for p in paths.get(name.lower(), []):
        if os.path.exists(p):
            return p
    return None   # No encontrado — nunca devolver el nombre como string

def open_url(url: str, browser: str = None) -> str:
    if not url.startswith("http"):
        url = "https://" + url

    # Intentar con el navegador solicitado o Opera GX por defecto
    for browser_name in ([browser.lower()] if browser else ["opera gx"]):
        exe = find_browser(browser_name)
        if exe:
            try:
                subprocess.Popen([exe, url])
                return f"Abriendo {url} en {browser_name}"
            except Exception:
                pass

    # Fallback final: webbrowser del sistema (abre el navegador predeterminado)
    webbrowser.open(url)
    return f"Abriendo {url} en el navegador predeterminado"

# ─── Aplicaciones ─────────────────────────────────────────────────────────────

# Imports para el motor de apps
import unicodedata as _ucd
import threading as _thr
from difflib import SequenceMatcher as _SM

def _anorm(s):
    s = s.lower().strip()
    s = _ucd.normalize("NFD", s)
    return "".join(c for c in s if _ucd.category(c) != "Mn")

def _asim(a, b):
    return _SM(None, _anorm(a), _anorm(b)).ratio()

def _user_folder(name: str):
    """Devuelve la ruta de una carpeta especial del usuario si existe."""
    folder_map = {
        "descargas":    os.path.expanduser("~/Downloads"),
        "downloads":    os.path.expanduser("~/Downloads"),
        "documentos":   os.path.expanduser("~/Documents"),
        "documents":    os.path.expanduser("~/Documents"),
        "escritorio":   os.path.expanduser("~/Desktop"),
        "desktop":      os.path.expanduser("~/Desktop"),
        "imagenes":     os.path.expanduser("~/Pictures"),
        "pictures":     os.path.expanduser("~/Pictures"),
        "fotos":        os.path.expanduser("~/Pictures"),
        "videos":       os.path.expanduser("~/Videos"),
        "musica":       os.path.expanduser("~/Music"),
        "music":        os.path.expanduser("~/Music"),
        "inicio":       os.path.expanduser("~"),
        "home":         os.path.expanduser("~"),
        "disco c":      "C:\\",
        "unidad c":     "C:\\",
        "disco d":      "D:\\",
        "unidad d":     "D:\\",
    }
    q = _anorm(name)
    if q in folder_map:
        p = folder_map[q]
        return p if os.path.exists(p) else None
    best_k, best_s = None, 0.0
    for k in folder_map:
        s = _asim(q, k)
        if s > best_s:
            best_s = s; best_k = k
    if best_k and best_s >= 0.72:
        p = folder_map[best_k]
        return p if os.path.exists(p) else None
    return None

_ALIASES = {
    "configuracion": "ms-settings:", "ajustes": "ms-settings:", "settings": "ms-settings:",
    "panel de control": "control", "panel control": "control",
    "administrador de tareas": "taskmgr", "task manager": "taskmgr",
    "explorador de archivos": "explorer", "explorador": "explorer",
    "file explorer": "explorer", "mi pc": "explorer",
    "bloc de notas": "notepad", "notepad": "notepad",
    "block de notas": "notepad", "blok de notas": "notepad",
    "calculadora": "calc", "calculator": "calc",
    "paint": "mspaint", "paint 3d": "ms-paint3d:",
    "cmd": "cmd", "terminal": "cmd", "consola": "cmd",
    "powershell": "powershell",
    "registro": "regedit",
    "recortes": "snippingtool", "captura de pantalla": "snippingtool",
    "administrador de dispositivos": "devmgmt.msc",
    "servicios": "services.msc",
    "chrome": "chrome", "google chrome": "chrome",
    "firefox": "firefox",
    "edge": "msedge", "microsoft edge": "msedge",
    "word": "winword", "excel": "excel",
    "powerpoint": "powerpnt", "outlook": "outlook",
    "vscode": "code", "vs code": "code", "visual studio code": "code",
    "correo": "ms-mail:", "mail": "ms-mail:",
    "calendario": "ms-calendar:", "camara": "ms-camera:",
    "fotos": "ms-photos:", "tienda": "ms-windows-store:",
    "windows store": "ms-windows-store:", "microsoft store": "ms-windows-store:",
    "xbox": "xbox:", "mapas": "bingmaps:", "alarma": "ms-clock:",
    "reloj": "ms-clock:", "clima": "msnweather:",
    "grabadora de voz": "ms-callrecording:", "grabadora": "ms-callrecording:",
    "bloc notas": "notepad", "wordpad": "wordpad",
    "administrador de disco": "diskmgmt.msc",
    "limpieza de disco": "cleanmgr",
    "desfragmentador": "dfrgui",
    "informacion del sistema": "msinfo32",
    "monitor de recursos": "resmon",
    "monitor de rendimiento": "perfmon",
}

def _get_special():
    u = os.environ.get("USERNAME", "")
    return {
        "opera gx": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\Opera GX\\launcher.exe",
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Opera Software\\Opera GX Stable\\launcher.exe",
            "C:\\Program Files\\Opera GX\\launcher.exe",
            "C:\\Program Files (x86)\\Opera GX\\launcher.exe",
        ],
        "opera": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\Opera GX\\launcher.exe",
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Opera Software\\Opera GX Stable\\launcher.exe",
        ],
        "spotify": [
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Spotify\\Spotify.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Microsoft\\WindowsApps\\Spotify.exe",
        ],
        "discord": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Discord\\Update.exe",
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Discord\\Discord.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Discord\\app-" + _latest_discord_ver(u) + "\\Discord.exe",
        ],
        "steam": [
            "C:\\Program Files (x86)\\Steam\\Steam.exe",
            "C:\\Program Files\\Steam\\Steam.exe",
        ],
        "telegram": [
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Telegram Desktop\\Telegram.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Telegram Desktop\\Telegram.exe",
        ],
        "whatsapp": [
            "C:\\Users\\" + u + "\\AppData\\Local\\WhatsApp\\WhatsApp.exe",
            "C:\\Users\\" + u + "\\AppData\\Roaming\\WhatsApp\\WhatsApp.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\WhatsApp\\WhatsApp.exe",
        ],
        "vlc": [
            "C:\\Program Files\\VideoLAN\\VLC\\vlc.exe",
            "C:\\Program Files (x86)\\VideoLAN\\VLC\\vlc.exe",
        ],
        "vs code": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe",
        ],
        "vscode": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe",
        ],
        "visual studio": [
            "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\Common7\\IDE\\devenv.exe",
            "C:\\Program Files\\Microsoft Visual Studio\\2022\\Professional\\Common7\\IDE\\devenv.exe",
            "C:\\Program Files (x86)\\Microsoft Visual Studio\\2019\\Community\\Common7\\IDE\\devenv.exe",
        ],
        "zoom": [
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Zoom\\bin\\Zoom.exe",
            "C:\\Program Files\\Zoom\\bin\\Zoom.exe",
            "C:\\Program Files (x86)\\Zoom\\bin\\Zoom.exe",
        ],
        "teams": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Microsoft\\Teams\\Update.exe",
            "C:\\Program Files\\Microsoft\\Teams\\current\\Teams.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\Teams\\current\\Teams.exe",
        ],
        "skype": [
            "C:\\Program Files (x86)\\Microsoft\\Skype for Desktop\\Skype.exe",
            "C:\\Program Files\\Microsoft\\Skype for Desktop\\Skype.exe",
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Microsoft\\Skype for Desktop\\Skype.exe",
        ],
        "slack": [
            "C:\\Users\\" + u + "\\AppData\\Local\\slack\\slack.exe",
            "C:\\Users\\" + u + "\\AppData\\Roaming\\Slack\\slack.exe",
        ],
        "obs": [
            "C:\\Program Files\\obs-studio\\bin\\64bit\\obs64.exe",
            "C:\\Program Files (x86)\\obs-studio\\bin\\32bit\\obs32.exe",
            "C:\\Program Files\\OBS Studio\\bin\\64bit\\obs64.exe",
        ],
        "obs studio": [
            "C:\\Program Files\\obs-studio\\bin\\64bit\\obs64.exe",
            "C:\\Program Files\\OBS Studio\\bin\\64bit\\obs64.exe",
        ],
        "notepad++": [
            "C:\\Program Files\\Notepad++\\notepad++.exe",
            "C:\\Program Files (x86)\\Notepad++\\notepad++.exe",
        ],
        "7zip": [
            "C:\\Program Files\\7-Zip\\7zFM.exe",
            "C:\\Program Files (x86)\\7-Zip\\7zFM.exe",
        ],
        "winrar": [
            "C:\\Program Files\\WinRAR\\WinRAR.exe",
            "C:\\Program Files (x86)\\WinRAR\\WinRAR.exe",
        ],
        "chrome": [
            "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
            "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Google\\Chrome\\Application\\chrome.exe",
        ],
        "epic games": [
            "C:\\Program Files (x86)\\Epic Games\\Launcher\\Portal\\Binaries\\Win32\\EpicGamesLauncher.exe",
            "C:\\Program Files\\Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe",
        ],
        "battle.net": [
            "C:\\Program Files (x86)\\Battle.net\\Battle.net.exe",
            "C:\\Program Files\\Battle.net\\Battle.net.exe",
        ],
        "blizzard": [
            "C:\\Program Files (x86)\\Battle.net\\Battle.net.exe",
        ],
        "origin": [
            "C:\\Program Files (x86)\\Origin\\Origin.exe",
            "C:\\Program Files\\Origin\\Origin.exe",
        ],
        "ea": [
            "C:\\Program Files\\Electronic Arts\\EA Desktop\\EA Desktop\\EADesktop.exe",
        ],
        "ubisoft connect": [
            "C:\\Program Files (x86)\\Ubisoft\\Ubisoft Game Launcher\\UbisoftConnect.exe",
        ],
        "figma": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Figma\\Figma.exe",
        ],
        "postman": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Postman\\Postman.exe",
        ],
        "android studio": [
            "C:\\Program Files\\Android\\Android Studio\\bin\\studio64.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Google\\AndroidStudio\\bin\\studio64.exe",
        ],
        "gimp": [
            "C:\\Program Files\\GIMP 2\\bin\\gimp-2.10.exe",
            "C:\\Program Files\\GIMP 3\\bin\\gimp-3.0.exe",
        ],
        "photoshop": [
            "C:\\Program Files\\Adobe\\Adobe Photoshop 2024\\Photoshop.exe",
            "C:\\Program Files\\Adobe\\Adobe Photoshop 2023\\Photoshop.exe",
        ],
        "premiere": [
            "C:\\Program Files\\Adobe\\Adobe Premiere Pro 2024\\Adobe Premiere Pro.exe",
        ],
        "after effects": [
            "C:\\Program Files\\Adobe\\Adobe After Effects 2024\\Support Files\\AfterFX.exe",
        ],
        "illustrator": [
            "C:\\Program Files\\Adobe\\Adobe Illustrator 2024\\Support Files\\Contents\\Windows\\Illustrator.exe",
        ],
        "wps office": [
            "C:\\Program Files (x86)\\Kingsoft\\WPS Office\\office6\\wps.exe",
        ],
        "libreoffice": [
            "C:\\Program Files\\LibreOffice\\program\\soffice.exe",
            "C:\\Program Files (x86)\\LibreOffice\\program\\soffice.exe",
        ],
        "winamp": [
            "C:\\Program Files\\Winamp\\winamp.exe",
            "C:\\Program Files (x86)\\Winamp\\winamp.exe",
        ],
        "foobar2000": [
            "C:\\Program Files\\foobar2000\\foobar2000.exe",
            "C:\\Program Files (x86)\\foobar2000\\foobar2000.exe",
        ],
        "pot player": [
            "C:\\Program Files\\DAUM\\PotPlayer\\PotPlayerMini64.exe",
            "C:\\Program Files (x86)\\DAUM\\PotPlayer\\PotPlayerMini.exe",
        ],
        "potplayer": [
            "C:\\Program Files\\DAUM\\PotPlayer\\PotPlayerMini64.exe",
        ],
        "mpv": [
            "C:\\Program Files\\mpv\\mpv.exe",
        ],
        "putty": [
            "C:\\Program Files\\PuTTY\\putty.exe",
            "C:\\Program Files (x86)\\PuTTY\\putty.exe",
        ],
        "filezilla": [
            "C:\\Program Files\\FileZilla FTP Client\\filezilla.exe",
            "C:\\Program Files (x86)\\FileZilla FTP Client\\filezilla.exe",
        ],
        "winscp": [
            "C:\\Program Files\\WinSCP\\WinSCP.exe",
            "C:\\Program Files (x86)\\WinSCP\\WinSCP.exe",
        ],
        "cpu-z": [
            "C:\\Program Files\\CPUID\\CPU-Z\\cpuz.exe",
            "C:\\Program Files (x86)\\CPUID\\CPU-Z\\cpuz.exe",
        ],
        "gpu-z": [
            "C:\\Program Files\\GPU-Z\\GPU-Z.exe",
        ],
        "hwinfo": [
            "C:\\Program Files\\HWiNFO64\\HWiNFO64.exe",
            "C:\\Program Files (x86)\\HWiNFO32\\HWiNFO32.exe",
        ],
        "msi afterburner": [
            "C:\\Program Files (x86)\\MSI Afterburner\\MSIAfterburner.exe",
        ],
        "geforce experience": [
            "C:\\Program Files\\NVIDIA Corporation\\NVIDIA GeForce Experience\\NVIDIA GeForce Experience.exe",
        ],
        "bitwarden": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Bitwarden\\Bitwarden.exe",
            "C:\\Program Files\\Bitwarden\\Bitwarden.exe",
        ],
        "1password": [
            "C:\\Users\\" + u + "\\AppData\\Local\\1Password\\app\\8\\1Password.exe",
        ],
        "notion": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\Notion\\Notion.exe",
        ],
        "obsidian": [
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\obsidian\\Obsidian.exe",
        ],
        "anki": [
            "C:\\Program Files\\Anki\\anki.exe",
            "C:\\Users\\" + u + "\\AppData\\Local\\Programs\\Anki\\anki.exe",
        ],
    }

def _latest_discord_ver(u: str) -> str:
    """Detecta la version mas reciente de Discord instalada."""
    try:
        base = f"C:\\Users\\{u}\\AppData\\Local\\Discord"
        if os.path.isdir(base):
            versions = [d for d in os.listdir(base) if d.startswith("app-")]
            if versions:
                return sorted(versions)[-1].replace("app-", "")
    except Exception:
        pass
    return "1.0.0"

# Cache de accesos directos del menu inicio
_lnk_cache: dict = {}
_lnk_lock  = _thr.Lock()

def _build_lnk_cache():
    found = {}
    u = os.environ.get("USERNAME", "")
    dirs = [
        "C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs",
        "C:\\Users\\" + u + "\\AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs",
    ]
    for base in dirs:
        if not os.path.isdir(base):
            continue
        for root, _, files in os.walk(base):
            for f in files:
                if f.lower().endswith(".lnk"):
                    key = _anorm(f[:-4])
                    found[key] = os.path.join(root, f)
    with _lnk_lock:
        _lnk_cache.update(found)

_thr.Thread(target=_build_lnk_cache, daemon=True, name="LnkCache").start()

def _do_launch(target: str, label: str, correction: str = "") -> str:
    suffix = (" (entendi '" + correction + "')" ) if correction else ""
    try:
        if target.startswith("ms-settings:"):
            subprocess.Popen("start ms-settings:", shell=True)
        elif os.path.exists(target) and target.endswith(".lnk"):
            os.startfile(target)
        elif os.path.exists(target) and target.endswith(".exe"):
            if "Discord" in target and "Update.exe" in target:
                subprocess.Popen([target, "--processStart", "Discord.exe"])
            else:
                subprocess.Popen([target])
        else:
            # comando del sistema (notepad, calc, etc)
            subprocess.Popen(target, shell=True)
        return "Abriendo " + label + suffix
    except Exception as e:
        return "No pude abrir " + label + ": " + str(e) + suffix

def open_app(name: str) -> str:
    q = _anorm(name)

    # 0) ¿Es una carpeta especial del usuario? (Descargas, Documentos, etc.)
    folder_path = _user_folder(name)
    if folder_path:
        try:
            subprocess.Popen(["explorer", folder_path])
            return f"Abriendo carpeta: {folder_path}"
        except Exception as e:
            return f"No pude abrir la carpeta {folder_path}: {e}"

    # 0b) ¿Es una ruta absoluta que existe en el disco?
    if len(name) > 3 and (name[1:3] == ":\\" or name.startswith("/")) and os.path.exists(name):
        try:
            if os.path.isdir(name):
                subprocess.Popen(["explorer", name])
                return f"Abriendo carpeta: {name}"
            else:
                os.startfile(name)
                return f"Abriendo: {name}"
        except Exception as e:
            return f"No pude abrir {name}: {e}"

    # 0c) Apps UWP/Store: WhatsApp, Claude AI web, etc. por nombre exacto conocido
    uwp_map = {
        "whatsapp": "shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App",
        "claude": "https://claude.ai",
        "claude ai": "https://claude.ai",
    }
    if q in uwp_map:
        target = uwp_map[q]
        if target.startswith("http"):
            return open_url(target)
        try:
            subprocess.Popen(f'explorer "{target}"', shell=True)
            return f"Abriendo {name}"
        except Exception:
            pass

    # 1) Rutas especiales con similitud >= 0.75
    for key, paths in _get_special().items():
        score = _asim(q, _anorm(key))
        if score >= 0.75:
            correction = key if score < 0.95 else ""
            for p in paths:
                if os.path.exists(p):
                    return _do_launch(p, key, correction)
            # Si ninguna ruta existe, buscar el exe en toda la PC
            break

    # 2) Alias exacto del sistema
    for alias, cmd in _ALIASES.items():
        if _anorm(alias) == q:
            return _do_launch(cmd, alias)

    # 3) Alias con typo
    best_a, best_s = None, 0.0
    for alias in _ALIASES:
        s = _asim(q, _anorm(alias))
        if s > best_s:
            best_s = s; best_a = alias
    if best_s >= 0.70:
        correction = best_a if best_s < 0.95 else ""
        return _do_launch(_ALIASES[best_a], best_a, correction)

    # 4) Cache de .lnk del menu inicio
    with _lnk_lock:
        cache = dict(_lnk_cache)
    best_l, best_ls, best_ln = None, 0.0, None
    for lname, lpath in cache.items():
        s = _asim(q, lname)
        if s > best_ls:
            best_ls = s; best_l = lpath; best_ln = lname
    if best_l and best_ls >= 0.55:
        correction = best_ln if best_ls < 0.92 else ""
        return _do_launch(best_l, best_ln or name, correction)

    # 5) Busqueda en carpetas de instalacion comunes
    u = os.environ.get("USERNAME", "")
    search_dirs = [
        "C:\\Program Files",
        "C:\\Program Files (x86)",
        "C:\\Users\\" + u + "\\AppData\\Local\\Programs",
        "C:\\Users\\" + u + "\\AppData\\Roaming",
        "C:\\Users\\" + u + "\\AppData\\Local",
    ]
    candidates = []
    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        try:
            for folder in os.listdir(base):
                fpath = os.path.join(base, folder)
                if not os.path.isdir(fpath):
                    continue
                s = _asim(q, _anorm(folder))
                if s >= 0.55:
                    # buscar el exe principal dentro
                    try:
                        for f in os.listdir(fpath):
                            if f.lower().endswith(".exe"):
                                candidates.append((s, os.path.join(fpath, f), folder))
                                break
                    except Exception:
                        pass
        except Exception:
            pass

    if candidates:
        candidates.sort(key=lambda x: -x[0])
        score, exe, folder = candidates[0]
        correction = folder if score < 0.92 else ""
        return _do_launch(exe, folder, correction)

    return "No encontre ninguna app parecida a '" + name + "'. Asegurate de que este instalada."


# ─── Spotify (control via URI y teclas multimedia) ────────────────────────────

def _ensure_spotify_running() -> bool:
    """Abre Spotify si no esta corriendo. Retorna True si ya estaba abierto."""
    username = os.environ.get("USERNAME", "")
    spotify_paths = [
        rf"C:\Users\{username}\AppData\Roaming\Spotify\Spotify.exe",
        rf"C:\Users\{username}\AppData\Local\Microsoft\WindowsApps\Spotify.exe",
    ]
    for proc in psutil.process_iter(["name", "status", "exe"]):
        try:
            pname  = (proc.info.get("name") or "").lower()
            status = proc.info.get("status", "")
            exe    = (proc.info.get("exe") or "").lower()
            is_main = pname == "spotify.exe" and "helper" not in exe and "crash" not in exe
            if is_main and status not in ("zombie", "dead", "stopped"):
                return True  # ya estaba corriendo
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    # Abrir Spotify
    for path in spotify_paths:
        if os.path.exists(path):
            try:
                subprocess.Popen([path])
                time.sleep(4)
                return False
            except Exception:
                continue
    try:
        subprocess.Popen("start spotify:", shell=True)
        time.sleep(4)
        return False
    except Exception:
        pass
    return False

def spotify_search(query: str) -> str:
    """Abre Spotify (si no esta corriendo) y busca via URI."""
    import urllib.parse

    # Detectar si el usuario quiere sus canciones que le gustan
    q_norm = _anorm(query)
    liked_keywords = ["me gusta", "me gustan", "liked", "favoritas", "favoritos",
                      "que me gustan", "mis canciones", "guardadas"]
    is_liked = any(kw in q_norm for kw in liked_keywords)

    _ensure_spotify_running()

    if is_liked:
        # Abrir coleccion "Me gusta" directamente
        uri = "spotify:user:liked-songs"
        try:
            subprocess.Popen(f'start "" "spotify:collection:tracks"', shell=True)
            time.sleep(1.5)
            # Reproducir con space
            pyautogui.press("space")
            return "Reproduciendo tus canciones que te gustan en Spotify"
        except Exception:
            pass

    # Buscar via URI de Spotify y luego reproducir el primer resultado
    uri = f"spotify:search:{urllib.parse.quote(query)}"
    try:
        subprocess.Popen(f'start "" "{uri}"', shell=True)
        time.sleep(2.5)
        # Intentar reproducir el primer resultado (Enter selecciona y doble clic reproduce)
        try:
            import pygetwindow as gw
            wins = [w for w in gw.getAllWindows() if "spotify" in w.title.lower()]
            if wins:
                wins[0].activate()
                time.sleep(0.5)
        except Exception:
            pass
        # Presionar Enter para reproducir el primer resultado de la busqueda
        pyautogui.press("enter")
        return f"Buscando y reproduciendo en Spotify: {query}"
    except Exception:
        return open_url(f"https://open.spotify.com/search/{urllib.parse.quote(query)}")

def spotify_control(action: str) -> str:
    key_map = {
        "play_pause": "playpause",
        "next":       "nexttrack",
        "prev":       "prevtrack",
    }
    key = key_map.get(action)
    if key:
        pyautogui.press(key)
        return f"Spotify: {action}"
    return f"Accion desconocida: {action}"

def spotify_volume(level: int) -> str:
    # Spotify no tiene API directa, abrimos la URL con volumen via web player
    # Alternativa: usar pyautogui para buscar la ventana y ajustar
    try:
        import pygetwindow as gw
        wins = gw.getWindowsWithTitle("Spotify")
        if wins:
            wins[0].activate()
            time.sleep(0.3)
            # Ctrl+Shift+arriba/abajo no es estandar en Spotify Desktop
            # Mejor: ajustar volumen del sistema para Spotify via nircmd si disponible
            # Fallback: usar el volumen del sistema directamente
            pyautogui.hotkey("win", "s")
            time.sleep(0.2)
            pyautogui.typewrite("volumen", interval=0.05)
            return f"Volumen solicitado: {level}%"
    except Exception:
        pass
    return f"No pude ajustar el volumen de Spotify a {level}%"

# ─── YouTube ──────────────────────────────────────────────────────────────────

def play_youtube_first(query: str) -> str:
    import urllib.request, urllib.parse
    try:
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(query)}"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        with urllib.request.urlopen(req, timeout=8) as r:
            html = r.read().decode("utf-8", errors="ignore")
        ids = re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', html)
        seen, unique = set(), []
        for v in ids:
            if v not in seen:
                seen.add(v); unique.append(v)
        if unique:
            return open_url(f"https://www.youtube.com/watch?v={unique[0]}")
    except Exception:
        pass
    return open_url(f"https://www.youtube.com/results?search_query={urllib.parse.quote(query)}")

# ─── Mouse y teclado ──────────────────────────────────────────────────────────

def mouse_click(x: int, y: int) -> str:
    pyautogui.click(x, y)
    return f"Clic en ({x}, {y})"

def mouse_move(x: int, y: int) -> str:
    pyautogui.moveTo(x, y, duration=0.3)
    return f"Mouse movido a ({x}, {y})"

def keyboard_type(text: str) -> str:
    """
    Escribe texto usando el portapapeles para soportar acentos, enyes y
    cualquier caracter especial. Mucho mas fiable que typewrite().
    """
    try:
        import pyperclip
        pyperclip.copy(text)
        time.sleep(0.15)   # Dar tiempo al clipboard
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.1)
        return f"Escrito: {text[:40]}"
    except ImportError:
        # Fallback: typewrite con interval mas alto para dar tiempo al OS
        # Solo funciona bien con caracteres ASCII basicos
        safe_text = text.encode("ascii", errors="ignore").decode("ascii")
        pyautogui.typewrite(safe_text, interval=0.07)
        return f"Escrito (sin acentos): {safe_text[:40]}"

def keyboard_hotkey(keys: str) -> str:
    parts = [k.strip() for k in keys.split("+")]
    pyautogui.hotkey(*parts)
    return f"Atajo: {keys}"

# ─── Comandos seguros ─────────────────────────────────────────────────────────

def run_command(cmd: str) -> str:
    safe = ["dir","echo","date","time","ipconfig","ping","whoami",
            "systeminfo","tasklist","ver","type","cd","hostname","netstat"]
    if not any(cmd.lower().strip().startswith(p) for p in safe):
        return f"Comando no permitido: {cmd}"
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=10, encoding="cp850")
        out = r.stdout or r.stderr
        return out[:600] if out else "(sin salida)"
    except Exception as e:
        return f"Error: {e}"

# ─── Ejecutor de acciones multiples ──────────────────────────────────────────

def execute_actions(text: str) -> tuple[str, list[str]]:
    """
    Extrae y ejecuta TODAS las acciones JSON del texto de respuesta.
    Usa regex para encontrar JSON aunque haya texto en la misma linea.
    """
    results     = []
    found_jsons = []

    for match in re.finditer(r'\{[^{}]*"action"\s*:[^{}]*\}', text):
        raw = match.group(0)
        try:
            action = json.loads(raw)
            if "action" in action:
                found_jsons.append(raw)
                result = dispatch_action(action)
                if result:
                    results.append(result)
        except json.JSONDecodeError:
            pass

    clean_text = text
    for js in found_jsons:
        clean_text = clean_text.replace(js, "")
    clean_lines = [l for l in clean_text.split("\n") if l.strip()]
    return "\n".join(clean_lines).strip(), results

def dispatch_action(action: dict) -> str | None:
    act = action.get("action", "")

    if act == "open_app":
        return open_app(action.get("target", ""))

    elif act == "open_folder":
        target = action.get("target", "")
        folder_path = _user_folder(target)
        if folder_path:
            try:
                subprocess.Popen(["explorer", folder_path])
                return f"Abriendo carpeta: {folder_path}"
            except Exception as e:
                return f"No pude abrir {folder_path}: {e}"
        return open_app(target)  # fallback a open_app

    elif act == "open_url":
        return open_url(action.get("target", ""), action.get("browser"))

    elif act == "open_youtube":
        q = action.get("query", "")
        return open_url(f"https://www.youtube.com/results?search_query={q.replace(' ','+')}")

    elif act == "play_youtube":
        return play_youtube_first(action.get("query", ""))

    elif act == "search_web":
        q = action.get("query", "")
        return open_url(f"https://www.google.com/search?q={q.replace(' ','+')}")

    elif act == "spotify_search":
        return spotify_search(action.get("query", ""))

    elif act == "spotify_play_liked":
        _ensure_spotify_running()
        try:
            subprocess.Popen('start "" "spotify:collection:tracks"', shell=True)
            time.sleep(1.5)
            pyautogui.press("space")
            return "Reproduciendo canciones que te gustan en Spotify"
        except Exception as e:
            return f"No pude abrir las canciones que te gustan: {e}"

    elif act == "spotify_play_pause":
        return spotify_control("play_pause")

    elif act == "spotify_next":
        return spotify_control("next")

    elif act == "spotify_prev":
        return spotify_control("prev")

    elif act == "spotify_volume":
        return spotify_volume(int(action.get("level", 50)))

    elif act == "run_command":
        return run_command(action.get("cmd", ""))

    elif act == "mouse_click":
        return mouse_click(int(action.get("x", 0)), int(action.get("y", 0)))

    elif act == "mouse_move":
        return mouse_move(int(action.get("x", 0)), int(action.get("y", 0)))

    elif act == "keyboard_type":
        return keyboard_type(action.get("text", ""))

    elif act == "keyboard_hotkey":
        return keyboard_hotkey(action.get("keys", ""))

    elif act == "screenshot_now":
        # Solo captura, el frontend la pedira por separado
        return "Captura de pantalla tomada"

    elif act == "save_memory":
        save_memory(action.get("key", "dato"), action.get("value", ""))
        return f"Recordado: {action.get('key')} = {action.get('value')}"

    elif act == "wait":
        secs = float(action.get("seconds", 1))
        time.sleep(min(secs, 5))  # max 5s de espera
        return None

    return None

# ─── TTS ──────────────────────────────────────────────────────────────────────

def synthesize_speech(text: str) -> bytes | None:
    try:
        import edge_tts
        # Limpiar JSON y lineas vacias
        clean = re.sub(r'\{.*?"action".*?\}', '', text)
        clean_lines = [l for l in clean.split("\n") if l.strip() and l.strip() not in ('.', ',', '-', '...')]
        clean_text = " " + "\n".join(clean_lines).strip()
        if not clean_text:
            return None

        async def _run():
            communicate  = edge_tts.Communicate(clean_text, VOICE_TTS, rate=VOICE_RATE, pitch=VOICE_PITCH)
            audio_bytes  = b""
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_bytes += chunk["data"]
            return audio_bytes

        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_run())
        finally:
            loop.close()
    except ImportError:
        print("  [TTS] Instala: pip install edge-tts")
        return None
    except Exception as e:
        print(f"  [TTS] Error: {e}")
        return None

# ─── STT ──────────────────────────────────────────────────────────────────────

def transcribe_audio(audio_bytes: bytes) -> str:
    """
    Transcribe audio usando Groq Whisper (mismo cliente que ya usamos).
    Acepta WebM directamente sin necesitar ffmpeg ni speech_recognition.
    """
    tmp_path = None
    try:
        # Guardar el audio WebM en un archivo temporal
        with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        # Usar Groq Whisper — mismo API key, sin dependencias extra
        with open(tmp_path, "rb") as audio_file:
            transcription = groq_client.audio.transcriptions.create(
                model="whisper-large-v3-turbo",
                file=("audio.webm", audio_file, "audio/webm"),
                language="es",
                response_format="text",
            )
        # Groq devuelve el texto directamente cuando response_format="text"
        result = transcription if isinstance(transcription, str) else str(transcription)
        return result.strip()

    except Exception as e:
        # Fallback: intentar con speech_recognition si está instalado
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            wav_path   = None
            converted  = False

            if tmp_path:
                wav_path = tmp_path.replace(".webm", ".wav")
                try:
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", tmp_path, "-ar", "16000", "-ac", "1", wav_path],
                        capture_output=True, timeout=10, check=True
                    )
                    converted = True
                except Exception:
                    wav_path = None

            if converted and wav_path and os.path.exists(wav_path):
                with sr.AudioFile(wav_path) as source:
                    audio = recognizer.record(source)
                return recognizer.recognize_google(audio, language="es-MX")
            else:
                return f"[Error STT: {e} — ffmpeg no disponible para fallback]"
        except Exception as e2:
            return f"[No se pudo transcribir: {e} / {e2}]"
    finally:
        # Limpiar archivos temporales
        for p in [tmp_path, tmp_path.replace(".webm", ".wav") if tmp_path else None]:
            try:
                if p and os.path.exists(p):
                    os.unlink(p)
            except Exception:
                pass

# ─── Rutas API ────────────────────────────────────────────────────────────────

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "online", "version": "3.0-deis", "name": "Deis",
                    "time": datetime.now().isoformat()})

@app.route("/api/sysinfo", methods=["GET"])
def sysinfo():
    return jsonify(get_system_info())

@app.route("/api/chat", methods=["POST"])
def chat():
    global conversation_history, current_session
    data        = request.json or {}
    user_msg    = data.get("message", "").strip()
    with_screen = data.get("screenshot", False)
    voice_mode  = data.get("voice", False)
    image_b64   = data.get("image", None)   # imagen pegada desde el frontend

    if not user_msg:
        return jsonify({"error": "Mensaje vacio"}), 400

    img_b64 = None
    model   = MODEL_TEXT

    # Captura de pantalla automatica si se solicita
    if with_screen:
        try:
            img_b64 = capture_screen()
            model   = MODEL_VISION
        except Exception as e:
            user_msg = f"[Error capturando pantalla: {e}] " + user_msg

    # Imagen pegada/adjuntada desde el frontend
    if image_b64 and not img_b64:
        img_b64 = image_b64
        model   = MODEL_VISION

    # Construir contenido del mensaje actual
    if img_b64:
        current_content = [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}},
            {"type": "text", "text": user_msg},
        ]
    else:
        current_content = user_msg

    system = build_system_prompt()
    if voice_mode:
        system += "\n\nMODO VOZ: Responde en maximo 2 oraciones. Muy breve y directo."

    messages_for_api = [
        {"role": "system", "content": system},
        *conversation_history,
        {"role": "user", "content": current_content},
    ]

    try:
        # Visión requiere Groq (Cerebras no soporta el modelo de visión)
        api_client = groq_client if model == MODEL_VISION else client
        response     = api_client.chat.completions.create(
            model=model, max_tokens=1024, messages=messages_for_api
        )
        assistant_text = response.choices[0].message.content
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    # Guardar en historial RAM
    conversation_history.append({"role": "user",      "content": user_msg})
    conversation_history.append({"role": "assistant", "content": assistant_text})
    if len(conversation_history) > 40:
        conversation_history = conversation_history[-40:]

    # Guardar en DB
    save_message(current_session, "user",      user_msg)
    save_message(current_session, "assistant", assistant_text)

    # Ejecutar acciones
    display_text, action_results = execute_actions(assistant_text)

    # TTS — siempre
    audio_b64 = None
    audio_bytes = synthesize_speech(display_text)
    if audio_bytes:
        audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")

    return jsonify({
        "response":       display_text,
        "action_results": action_results,
        "timestamp":      datetime.now().strftime("%H:%M:%S"),
        "model_used":     model,
        "audio":          audio_b64,
    })

@app.route("/api/tts", methods=["POST"])
def tts_endpoint():
    data  = request.json or {}
    text  = data.get("text", "").strip()
    if not text:
        return jsonify({"error": "Texto vacio"}), 400
    audio = synthesize_speech(text)
    if audio:
        return jsonify({"audio": base64.b64encode(audio).decode("utf-8")})
    return jsonify({"error": "No se pudo generar audio"}), 500

@app.route("/api/stt", methods=["POST"])
def stt_endpoint():
    audio_bytes = request.data
    if not audio_bytes:
        return jsonify({"error": "No se recibio audio"}), 400
    return jsonify({"text": transcribe_audio(audio_bytes)})

@app.route("/api/screenshot", methods=["GET"])
def screenshot_endpoint():
    try:
        return jsonify({"image": capture_screen()})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/upload", methods=["POST"])
def upload_file():
    """
    Recibe un archivo (imagen u otro) desde el frontend via multipart/form-data
    o como raw bytes con Content-Type adecuado.
    Devuelve la imagen como base64 para ser usada en /api/chat.
    """
    try:
        # Caso 1: multipart/form-data (input type=file)
        if request.files:
            f = request.files.get("file") or next(iter(request.files.values()), None)
            if f:
                data = f.read()
                mime = f.content_type or "image/jpeg"
                b64  = base64.b64encode(data).decode("utf-8")
                return jsonify({"image": b64, "mime": mime, "name": f.filename})

        # Caso 2: raw bytes (Content-Type: image/*)
        raw = request.data
        if raw:
            mime = request.content_type or "image/jpeg"
            b64  = base64.b64encode(raw).decode("utf-8")
            return jsonify({"image": b64, "mime": mime})

        # Caso 3: JSON con campo "data" (base64 ya codificado)
        jdata = request.get_json(silent=True)
        if jdata and jdata.get("data"):
            return jsonify({"image": jdata["data"], "mime": jdata.get("mime", "image/jpeg")})

        return jsonify({"error": "No se recibio ningun archivo"}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/clear", methods=["POST"])
def clear_history():
    global conversation_history, current_session
    conversation_history = []
    current_session      = datetime.now().strftime("session_%Y%m%d_%H%M%S")
    return jsonify({"status": "cleared", "session": current_session})

@app.route("/api/sessions", methods=["GET"])
def list_sessions():
    return jsonify(get_sessions())

@app.route("/api/sessions/<session_id>", methods=["GET"])
def get_session(session_id):
    return jsonify(get_session_messages(session_id))

@app.route("/api/memory", methods=["GET"])
def list_memory():
    return jsonify(get_all_memories())

@app.route("/api/memory", methods=["POST"])
def set_memory():
    data = request.json or {}
    save_memory(data.get("key", ""), data.get("value", ""))
    return jsonify({"status": "saved"})

# ─── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 55)
    print("  D.E.I.S  —  Digital Enhanced Intelligence System")
    print("=" * 55)

    # Inicializar base de datos
    init_db()
    print("  Memoria SQLite lista")

    # ─── API KEYS (sistema cifrado) ───────────────────────────
    if not CRYPTO_OK:
        print("  [ERROR] Necesitas instalar 'cryptography': pip install cryptography")
        sys.exit(1)

    key, groq_key = prompt_unlock_keys()

    if not groq_key:
        print("  ⚠️ Sin Groq, la voz puede fallar")

    # ─── CLIENTES ─────────────────────────────
    # Cliente principal → Cerebras
    if CerebrasClient:
        client = CerebrasClient(api_key=key)
        print("  Usando Cerebras AI ✓")
    else:
        print("  ⚠️ Cerebras no disponible, usando Groq")
        client = Groq(api_key=key)

    # Cliente de voz → Groq
    if groq_key:
        groq_client = Groq(api_key=groq_key)
        print("  Whisper STT: Groq ✓")
    else:
        groq_client = client
        print("  Whisper STT: fallback al cliente principal")

    # ─── INFO ─────────────────────────────
    print(f"  Modelo texto:  {MODEL_TEXT}")
    print(f"  Modelo vision: {MODEL_VISION}")
    print(f"  Voz:           {VOICE_TTS}")
    print(f"  Servidor:      http://localhost:{PORT}")
    print("  Abre deis_ui.html en tu navegador")
    print("  Voz: F9\n")

    # ─── RUN ─────────────────────────────
    app.run(host="0.0.0.0", port=PORT, debug=False)


# ─── CLI helper: resetear keys ────────────────────────────────────────────────
# Uso: python deis_agent.py --reset-keys
if len(sys.argv) > 1 and sys.argv[1] == "--reset-keys":
    print("\n  ╔══════════════════════════════════════════╗")
    print("  ║   RESET DE API KEYS                      ║")
    print("  ╚══════════════════════════════════════════╝")
    if keys_are_saved():
        confirm = input("  ¿Seguro que quieres borrar las keys guardadas? (s/N): ").strip().lower()
        if confirm == "s":
            KEYS_FILE.unlink(missing_ok=True)
            SALT_FILE.unlink(missing_ok=True)
            print("  Keys borradas. Reinicia DEIS para configurar nuevas.")
        else:
            print("  Cancelado.")
    else:
        print("  No hay keys guardadas todavía.")
    sys.exit(0)