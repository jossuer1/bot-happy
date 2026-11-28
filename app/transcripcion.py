import logging
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

import requests

from app.mensajeria import ErrorDeAudio, descargar_audio

MAX_BYTES_AUDIO = 20 * 1024 * 1024
registro = logging.getLogger("uvicorn.error")
# Limita conversiones y solicitudes simultáneas en servicios con poca RAM.
_bloqueo_audio = Lock()


def transcribir_audio(id_archivo: str):
    clave = os.getenv("GROQ_API_KEY")
    if not clave:
        raise ErrorDeAudio(
            "La transcripción aún no está configurada. Contacta al administrador para habilitarla."
        )
    with _bloqueo_audio, TemporaryDirectory(prefix="bot-happy-audio-") as carpeta:
        origen = Path(carpeta) / "source.audio"
        convertido = Path(carpeta) / "voice.mp3"
        registro.info("Descargando audio de WhatsApp")
        descargar_audio(id_archivo, origen, MAX_BYTES_AUDIO)
        registro.info("Convirtiendo audio para transcripción")
        try:
            subprocess.run(
                [
                    os.getenv("FFMPEG_BINARY", "ffmpeg"),
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-threads",
                    "1",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-i",
                    str(origen),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-b:a",
                    "32k",
                    "-threads",
                    "1",
                    "-fs",
                    str(MAX_BYTES_AUDIO + 1),
                    str(convertido),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except subprocess.CalledProcessError as error:
            raise ErrorDeAudio(
                "No pude leer ese audio. Envía otra nota de voz."
            ) from error
        if not convertido.exists() or convertido.stat().st_size == 0:
            raise ErrorDeAudio("El audio está vacío. Envía otra nota de voz.")
        if convertido.stat().st_size > MAX_BYTES_AUDIO:
            raise ErrorDeAudio(
                "El audio es demasiado largo. Envía una nota de voz más corta."
            )
        registro.info("Solicitando transcripción a la API")
        with convertido.open("rb") as audio:
            respuesta = requests.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {clave}"},
                data={
                    "model": os.getenv(
                        "GROQ_TRANSCRIPTION_MODEL", "whisper-large-v3-turbo"
                    ),
                    "language": "es",
                    "response_format": "json",
                },
                files={"file": ("voice.mp3", audio, "audio/mpeg")},
                timeout=(10, 120),
            )
        if respuesta.status_code >= 400:
            registro.error(
                "La API de transcripción respondió HTTP %s", respuesta.status_code
            )
            try:
                cuerpo = respuesta.json()
            except ValueError:
                cuerpo = {}
            detalle = cuerpo.get("error", {}) if isinstance(cuerpo, dict) else {}
            if not isinstance(detalle, dict):
                detalle = {}
            codigo = detalle.get("code")
            # Registrar solo códigos conocidos, sin cuerpos de respuesta ni claves.
            codigos_conocidos = {
                "rate_limit_exceeded",
                "invalid_api_key",
                "model_not_found",
            }
            if isinstance(codigo, str) and codigo in codigos_conocidos:
                registro.error("Código de la API de transcripción: %s", codigo)
            if respuesta.status_code in {401, 403}:
                registro.error("Revisar GROQ_API_KEY y los permisos del modelo en Groq")
                raise ErrorDeAudio(
                    "El servicio de transcripción está temporalmente inhabilitado. "
                    "Contacta al administrador y vuelve a enviar el audio cuando esté habilitado."
                )
        respuesta.raise_for_status()
        texto = respuesta.json().get("text", "").strip()
        if not texto:
            raise ErrorDeAudio(
                "No pude identificar palabras en el audio. Envía otra nota de voz más clara."
            )
        registro.info("Transcripción recibida; eliminando audio temporal")
        return texto
