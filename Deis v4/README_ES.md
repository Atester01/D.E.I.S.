# D.E.I.S — Digital Enhanced Intelligence System

> Asistente de IA local para Windows con voz, memoria persistente y control total de tu PC.

![Python](https://img.shields.io/badge/Python-3.9+-blue?logo=python)
![Windows](https://img.shields.io/badge/Windows-10%2F11-blue?logo=windows)
![License](https://img.shields.io/badge/License-MIT-green)
![Status](https://img.shields.io/badge/Status-En%20desarrollo-orange)

---

## ¿Qué es DEIS?

DEIS es un asistente de IA que corre **completamente en tu PC** y te permite controlar tu computadora con lenguaje natural. Habla con él por voz, pídele que abra apps, busque en internet, controle Spotify, tome capturas de pantalla y mucho más.

---

## Características

- **Voz bidireccional** — habla con F9, Deis te responde en voz (Edge TTS, español mexicano)
- **Memoria persistente** — recuerda conversaciones y datos personales entre sesiones (SQLite)
- **Múltiples acciones simultáneas** — puede abrir apps, escribir, hacer clic, todo a la vez
- **Control de Spotify** — busca canciones, pausa, siguiente, volumen
- **YouTube inteligente** — busca o abre directamente el primer resultado
- **Control de pantalla** — ve lo que tienes en pantalla, puede hacer clic y escribir
- **Imágenes adjuntas** — pega imágenes con Ctrl+V o arrastra archivos
- **Opera GX como navegador por defecto**
- **Interfaz glassmorphism** con acentos morados/rosados
- **Arranque automático** al encender Windows (sin abrir CMD)
- **API Keys cifradas** — tus keys nunca se guardan en texto plano
- **La contraseña no se muestra en el cmd, recomendamos usar numeros para no confundirse** Caracteres invisibles

---

## Requisitos

- Windows 10/11
- Python 3.9 o superior → [descargar](https://python.org)
- Cuenta gratuita en Groq → [console.groq.com](https://console.groq.com)
- Cuenta gratuita en Cerebras → [cloud.cerebras.ai](https://cloud.cerebras.ai)

---

## Instalación

### 1. Clona el repositorio

```bash
git clone https://github.com/tu-usuario/deis.git
cd deis
```

### 2. Instala las dependencias

Haz clic derecho en `instalar_deis.bat` → **Ejecutar como administrador**

O manualmente:
```bash
pip install groq pillow pyautogui flask flask-cors psutil edge-tts speechrecognition pygetwindow pyperclip cryptography
```

### 3. Consigue tus API Keys (gratis)

| API | Para qué | Link |
|-----|----------|------|
| **Cerebras** | Chat principal (muy rápido) | [cloud.cerebras.ai](https://cloud.cerebras.ai) |
| **Groq** | Voz (Whisper STT) y visión | [console.groq.com](https://console.groq.com) |

Ambas son **gratuitas** con generosos límites para uso personal.

### 4. Inicia DEIS

Doble clic en `deis_start.vbs` o desde terminal:
```bash
python deis_agent.py
```

La **primera vez** te pedirá:
1. Tu API Key de Cerebras
2. Tu API Key de Groq
3. Una contraseña de tu elección (solo tú la sabes)

Las keys quedan **cifradas en tu PC**. Nadie más puede verlas.

### 5. Abre la interfaz

Abre `deis_ui.html` en tu navegador.

---

## Uso

| Acción | Cómo |
|--------|------|
| Enviar mensaje | Escribe + Enter |
| Activar micrófono | F9 (o botón VOZ) |
| Detener grabación y enviar | F9 otra vez |
| Captura de pantalla | Botón 📸 |
| Pegar imagen | Ctrl+V en cualquier parte |
| Adjuntar imagen | Arrastra al panel derecho |
| Ver conversaciones pasadas | Panel izquierdo → Conversaciones |
| Nueva conversación | Botón 🗑 |

---

## Ejemplos de uso

```
"Abre Spotify y pon la primera canción de Bad Bunny"
"Busca el clima de hoy en Google"
"Reproduce el último beso en YouTube"
"Abre el bloc de notas y escribe una lista de tareas"
"¿Cómo está mi CPU y RAM?"
"Toma una captura y dime qué ves"
"Recuerda que mi nombre es Juan"
```

---

## Seguridad de API Keys

DEIS protege tus keys con **AES-256 + PBKDF2-SHA256 (480,000 iteraciones)**.

- Las keys se cifran con tu contraseña al configurar por primera vez
- En arranques siguientes solo necesitas tu contraseña
- El archivo `.enc` es inútil sin la contraseña
- Nada de esto se sube a GitHub (ver `.gitignore`)

Para resetear contraseña o cambiar keys:
```bash
python deis_agent.py --reset-keys
```

---

## Estructura del proyecto

```
deis/
├── deis_agent.py        # Servidor Flask + lógica del agente
├── deis_ui.html         # Interfaz web
├── instalar_deis.bat    # Instalador de dependencias
├── deis_start.vbs       # Arrancador silencioso
├── .gitignore
├── README.md
└── deis_data/           # generado localmente, NO se sube a GitHub
    ├── memory.db        # Tu historial y memorias
    ├── .deis_keys.enc   # Tus keys cifradas
    └── .deis_salt       # Sal criptográfica
```

---

## Modelos utilizados

| Uso | Modelo |
|-----|--------|
| Texto | `llama3.1-8b` (Cerebras) |
| Visión | `meta-llama/llama-4-scout-17b-16e-instruct` (Groq) |
| Voz TTS | `es-MX-DaliaNeural` (Edge TTS, gratis) |
| STT | Whisper via Groq |

---

## Contribuir

Las contribuciones son bienvenidas. Si quieres mejorar DEIS:

1. Haz fork del repositorio
2. Crea una rama: `git checkout -b feature/mi-mejora`
3. Haz tus cambios y commitea: `git commit -m "Agrega X feature"`
4. Push a tu rama: `git push origin feature/mi-mejora`
5. Abre un Pull Request

### Ideas para contribuir
- Soporte para otros navegadores
- Nuevas acciones del agente
- Soporte para macOS/Linux
- Más voces TTS
- Integración con otras APIs

---

## Preguntas frecuentes

**¿Es gratis?**
Sí. Tanto Cerebras como Groq tienen planes gratuitos suficientes para uso personal.

**¿Mis conversaciones se van a la nube?**
Las keys y el historial se guardan localmente. Las peticiones al modelo sí viajan a los servidores de Cerebras/Groq.

**¿Funciona en Mac o Linux?**
Por ahora está optimizado para Windows. Algunas funciones pueden funcionar en otros sistemas pero no está probado.

**Olvidé mi contraseña**
```bash
python deis_agent.py --reset-keys
```
Luego configura nuevas keys y contraseña al reiniciar.

---

## Licencia

MIT — úsalo, modifícalo, compártelo.
