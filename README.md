# Agente Gemini en Python

Agente básico en Python que utiliza la API de Gemini (`google-genai`) con soporte para lectura/escritura local, búsqueda web y selección de modelos.

## Requisitos

- Python 3.10 o superior
- Una clave de API de Gemini (`GEMINI_API_KEY`)

## Instalación

1. Clona este repositorio y entra en la carpeta:
   ```bash
   git clone <URL_DEL_REPOSITORIO>
   cd <NOMBRE_DEL_REPOSITORIO>
   ```

2. Crea y activa un entorno virtual:
   ```bash
   python -m venv .venv
   # En Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   # En Linux / macOS:
   source .venv/bin/activate
   ```

3. Instala las dependencias:
   ```bash
   pip install -r requirements.txt
   ```

## Uso

Configura tu `GEMINI_API_KEY` como variable de entorno (opcional; si no la configuras, el script te la pedirá al iniciar):

```powershell
$env:GEMINI_API_KEY="tu_api_key_aqui"
```

Ejecuta el agente:

```bash
python agente.tarea.py
```
