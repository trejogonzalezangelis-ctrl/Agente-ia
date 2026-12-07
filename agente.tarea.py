from datetime import datetime
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote_plus
import urllib.request
from google import genai
from google.genai import types

MODELO_POR_DEFECTO = "gemini-3.5-flash"

# Pool automático inicial: hasta 3.8 / 2.5 (no entra a Gemini 4 salvo que el usuario lo elija)
POOL_AUTO_INICIAL = [
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
]

# Catálogo completo disponible al ejecutar /modelos
CATALOGO_COMPLETO = [
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-4-argon",
    "gemini-decision-1",
]


def obtener_api_key() -> str:
  key = os.environ.get("GEMINI_API_KEY", "").strip()
  if not key:
    key = input("Pega tu GEMINI_API_KEY: ").strip()
  if not key:
    print("Error: falta la GEMINI_API_KEY.")
    sys.exit(1)
  return key


def mostrar_banner(modelo_actual: str):
  os.system("cls")
  print("=" * 70)
  print("  AGENTE GEMINI BASICO (LOCAL + WEB + POOL)")
  print(f"  Modelo por defecto / activo: {modelo_actual}")
  print("-" * 70)
  print(
      "  Comandos: /modelos | limpiar | guardar | notepad | script <archivo>"
      " | salir"
  )
  print("=" * 70)


def seleccionar_modelo_interactivo(
    modelo_actual: str, pool_activo: list[str]
) -> str:
  print("\n" + "-" * 60)
  print("  MODELOS DISPONIBLES (Presiona ENTER para mantener actual)")
  print("-" * 60)
  for i, m in enumerate(CATALOGO_COMPLETO, start=1):
    marca_actual = " [ACTIVO]" if m == modelo_actual else ""
    marca_pool = " (en auto-pool)" if m in pool_activo else " (manual/4+)"
    print(f"  {i:2d}. {m}{marca_actual}{marca_pool}")
  print("-" * 60)

  seleccion = input("Elige número o nombre y presiona ENTER: ").strip()
  if not seleccion:
    print(f"  [OK] Se mantiene: {modelo_actual}")
    return modelo_actual

  elegido = None
  if seleccion.isdigit():
    idx = int(seleccion) - 1
    if 0 <= idx < len(CATALOGO_COMPLETO):
      elegido = CATALOGO_COMPLETO[idx]
  else:
    elegido = seleccion

  if not elegido:
    print("  [Aviso] Selección inválida. Se mantiene el modelo actual.")
    return modelo_actual

  if elegido not in pool_activo:
    pool_activo.insert(0, elegido)

  print(f"  [OK] Modelo cambiado a: {elegido}")
  return elegido


def leer_local(ruta: str) -> str:
  """Lee un archivo de texto/CSV/JSON/código o lista el contenido de una carpeta local."""
  print(f"  [Tool -> leer_local: {ruta}]")
  p = Path(ruta.strip().strip('"').strip("'"))
  if not p.exists():
    return f"No existe la ruta local: {p}"
  if p.is_dir():
    items = [
        f"{'[DIR] ' if x.is_dir() else '[FILE] '}{x.name}"
        for x in sorted(p.iterdir())[:80]
    ]
    return f"Carpeta {p}:\n" + "\n".join(items)
  try:
    texto = p.read_text(encoding="utf-8", errors="replace")
    return texto[:10000] + ("\n...[truncado]" if len(texto) > 10000 else "")
  except Exception as e:
    return f"Error leyendo archivo: {e}"


def guardar_local(ruta: str, contenido: str) -> str:
  """Guarda o sobrescribe un archivo de texto o script en una ruta local."""
  print(f"  [Tool -> guardar_local: {ruta}]")
  p = Path(ruta.strip().strip('"').strip("'"))
  try:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(contenido, encoding="utf-8")
    return f"Archivo guardado en: {p.resolve()}"
  except Exception as e:
    return f"Error guardando archivo: {e}"


def ver_web_o_buscar(url_o_consulta: str) -> str:
  """Si recibe una URL (http/https) descarga su texto; si recibe una consulta, busca en la web."""
  print(f"  [Tool -> web: {url_o_consulta}]")
  objetivo = url_o_consulta.strip()
  headers = {"User-Agent": "Mozilla/5.0"}
  try:
    if objetivo.startswith(("http://", "https://")):
      req = urllib.request.Request(objetivo, headers=headers)
      with urllib.request.urlopen(req, timeout=12) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
      limpio = re.sub(
          r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.S | re.I
      )
      limpio = re.sub(r"<[^>]+>", " ", limpio)
      limpio = html.unescape(re.sub(r"\s+", " ", limpio)).strip()
      return limpio[:8000] if limpio else "Página sin texto legible."
    else:
      api_url = (
          f"[https://api.duckduckgo.com/?q=](https://api.duckduckgo.com/?q=){quote_plus(objetivo)}&format=json&no_html=1"
      )
      req = urllib.request.Request(api_url, headers=headers)
      with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
      lineas = []
      if data.get("AbstractText"):
        lineas.append(
            f"Resumen: {data['AbstractText']} ({data.get('AbstractURL', '')})"
        )
      for item in data.get("RelatedTopics", [])[:6]:
        if isinstance(item, dict) and item.get("Text"):
          lineas.append(f"- {item['Text']} | {item.get('FirstURL', '')}")
      return (
          "\n".join(lineas)
          if lineas
          else f"Sin resultados directos para: {objetivo}"
      )
  except Exception as e:
    return f"Error en consulta web: {e}"


def enviar_con_pool(
    client: genai.Client,
    historial: list[types.Content],
    pool_activo: list[str],
    modelo_actual: str,
):
  """Intenta enviar empezando por modelo_actual y rotando en silencio dentro de pool_activo."""
  orden = [modelo_actual] + [m for m in pool_activo if m != modelo_actual]
  for modelo in orden:
    try:
      resp = client.models.generate_content(
          model=modelo,
          contents=historial,
          config=types.GenerateContentConfig(
              system_instruction=(
                  "Eres un asistente básico de consola en español. Responde de"
                  " forma clara y práctica. Usa tus herramientas cuando el"
                  " usuario te dé una ruta local, pida guardar algo o pida"
                  " consultar/buscar en la web."
              ),
              tools=[leer_local, guardar_local, ver_web_o_buscar],
          ),
      )
      return resp.text or "(Sin respuesta de texto)", modelo
    except Exception:
      continue
  return (
      "No se pudo obtener respuesta en este momento (modelos saturados o sin"
      " cuota).",
      modelo_actual,
  )


def exportar_conversacion(registro_texto: list[str], abrir_notepad: bool = False):
  if not registro_texto:
    print("  [Aviso] Aún no hay mensajes para guardar.")
    return
  carpeta = Path("historial_chats")
  carpeta.mkdir(exist_ok=True)
  ts = datetime.now().strftime("%Y%m%d_%H%M%S")
  archivo = carpeta / f"sesion_{ts}.txt"
  archivo.write_text("\n\n".join(registro_texto), encoding="utf-8")
  print(f"  [OK] Conversación guardada en: {archivo.resolve()}")
  if abrir_notepad:
    subprocess.Popen(["notepad.exe", str(archivo.resolve())])
    print("  [OK] Abriendo en el Bloc de notas...")


def guardar_ultimo_script(ultimo_texto_ia: str, nombre_archivo: str):
  if not ultimo_texto_ia:
    print("  [Aviso] Todavía no hay ninguna respuesta de Gemini para guardar.")
    return
  bloques = re.findall(r"```[a-zA-Z0-9_+-]*\n(.*?)```", ultimo_texto_ia, flags=re.S)
  contenido = bloques[-1].strip() if bloques else ultimo_texto_ia.strip()
  destino = Path(nombre_archivo.strip().strip('"').strip("'"))
  destino.parent.mkdir(parents=True, exist_ok=True)
  destino.write_text(contenido, encoding="utf-8")
  print(f"  [OK] Script/resultado guardado en: {destino.resolve()}")


def main():
  os.system("title Agente Gemini Basico")
  api_key = obtener_api_key()
  client = genai.Client(api_key=api_key)

  pool_activo = list(POOL_AUTO_INICIAL)
  modelo_actual = MODELO_POR_DEFECTO
  historial: list[types.Content] = []
  registro_texto: list[str] = []
  ultimo_texto_ia = ""

  mostrar_banner(modelo_actual)

  while True:
    try:
      msg = input("\nTú > ").strip()
    except (KeyboardInterrupt, EOFError):
      print("\nSaliendo...")
      break

    if not msg:
      continue

    cmd = msg.lower().lstrip("/")

    if cmd in {"salir", "exit", "quit"}:
      break

    if cmd in {"modelos", "modelo"}:
      modelo_actual = seleccionar_modelo_interactivo(modelo_actual, pool_activo)
      continue

    if cmd in {"limpiar", "cls", "clear"}:
      historial.clear()
      registro_texto.clear()
      ultimo_texto_ia = ""
      mostrar_banner(modelo_actual)
      print("  [OK] Pantalla y memoria limpiadas.")
      continue

    if cmd == "guardar":
      exportar_conversacion(registro_texto, abrir_notepad=False)
      continue

    if cmd in {"notepad", "bloc"}:
      exportar_conversacion(registro_texto, abrir_notepad=True)
      continue

    if cmd.startswith("script"):
      partes = msg.split(" ", 1)
      nombre = (
          partes[1].strip()
          if len(partes) > 1 and partes[1].strip()
          else f"resultado_{datetime.now().strftime('%H%M%S')}.txt"
      )
      guardar_ultimo_script(ultimo_texto_ia, nombre)
      continue

    historial.append(
        types.Content(role="user", parts=[types.Part.from_text(text=msg)])
    )
    registro_texto.append(f"TÚ ({datetime.now().strftime('%H:%M:%S')}):\n{msg}")

    respuesta, modelo_usado = enviar_con_pool(
        client, historial, pool_activo, modelo_actual
    )
    ultimo_texto_ia = respuesta

    historial.append(
        types.Content(role="model", parts=[types.Part.from_text(text=respuesta)])
    )
    registro_texto.append(f"GEMINI ({modelo_usado}):\n{respuesta}")

    print(f"\nGemini ({modelo_usado}) > {respuesta}")


if __name__ == "__main__":
  main()
