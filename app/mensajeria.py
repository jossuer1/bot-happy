import os
from pathlib import Path
from urllib.parse import urlparse

import requests
from app.trazabilidad import registrar_evento


class ErrorDeAudio(ValueError):
    """Audio que el usuario debe volver a enviar corregido."""


def url_base_meta():
    version_api = os.getenv("WHATSAPP_API_VERSION", "v23.0")
    return f"https://graph.facebook.com/{version_api}"


def cabeceras_autorizacion():
    token = os.getenv("WHATSAPP_TOKEN")
    if not token:
        raise RuntimeError("Falta WHATSAPP_TOKEN")
    return {"Authorization": f"Bearer {token}"}


def enviar_mensaje(destinatario: str, contenido: dict):
    phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    if not phone_id:
        raise RuntimeError("Falta WHATSAPP_PHONE_NUMBER_ID")
    cuerpo = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": destinatario,
        **contenido,
    }
    registrar_evento(
        "whatsapp.request", payload=cuerpo, method="POST", endpoint="/messages"
    )
    respuesta = requests.post(
        f"{url_base_meta()}/{phone_id}/messages",
        headers=cabeceras_autorizacion(),
        json=cuerpo,
        timeout=(10, 30),
    )
    try:
        resultado = respuesta.json()
    except ValueError:
        resultado = {"non_json_response": True}
    registrar_evento(
        "whatsapp.response", payload=resultado, http_status=respuesta.status_code
    )
    respuesta.raise_for_status()
    return resultado


def enviar_texto(destinatario: str, texto: str):
    return enviar_mensaje(
        destinatario, {"type": "text", "text": {"preview_url": False, "body": texto}}
    )


def solicitar_ubicacion(destinatario: str):
    return enviar_mensaje(
        destinatario,
        {
            "type": "interactive",
            "interactive": {
                "type": "location_request_message",
                "body": {
                    "text": "¡Hola! Comparte tu ubicación para guardarla. También puedes enviar una nota de voz: la convertiré a texto y guardaré solo la transcripción."
                },
                "action": {"name": "send_location"},
            },
        },
    )


def descargar_audio(id_archivo: str, destino: Path, limite_bytes: int):
    if not id_archivo.isdigit():
        raise ValueError("Identificador de audio inválido")
    metadatos = requests.get(
        f"{url_base_meta()}/{id_archivo}",
        headers=cabeceras_autorizacion(),
        timeout=(10, 30),
    )
    metadatos.raise_for_status()
    datos = metadatos.json()
    if int(datos.get("file_size", 0)) > limite_bytes:
        raise ErrorDeAudio(
            "El audio es demasiado grande. Envía uno más corto (máximo 20 MB)."
        )
    # La URL proviene de Meta, nunca directamente del webhook.
    url = datos["url"]
    url_analizada = urlparse(url)
    servidor = url_analizada.hostname or ""
    dominios_permitidos = ("facebook.com", "fbcdn.net", "fbsbx.com")
    if url_analizada.scheme != "https" or not any(
        servidor == dominio or servidor.endswith("." + dominio)
        for dominio in dominios_permitidos
    ):
        raise ValueError("URL de descarga de Meta inválida")
    with requests.get(
        url,
        headers=cabeceras_autorizacion(),
        timeout=(10, 60),
        stream=True,
        allow_redirects=False,
    ) as respuesta:
        respuesta.raise_for_status()
        if respuesta.status_code != 200:
            raise RuntimeError("No se pudo descargar el audio")
        tamano = 0
        with destino.open("wb") as archivo:
            for bloque in respuesta.iter_content(chunk_size=65536):
                tamano += len(bloque)
                if tamano > limite_bytes:
                    raise ErrorDeAudio(
                        "El audio es demasiado grande. Envía uno más corto (máximo 20 MB)."
                    )
                archivo.write(bloque)
    if tamano == 0:
        raise ErrorDeAudio("El audio está vacío. Envía otra nota de voz.")
