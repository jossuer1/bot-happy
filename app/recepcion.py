from datetime import datetime, timezone
import math

from app.base_de_datos import coleccion_mensajes
from app.mensajeria import (
    ErrorDeAudio,
    solicitar_ubicacion,
    enviar_texto,
    enviar_mensaje,
)
from app import flujo
from app.transcripcion import transcribir_audio
from app.trazabilidad import registrar_evento
from app.whatsapp_flows import procesar_respuesta_flow, crear_confirmacion_flow


def validar_ubicacion(ubicacion):
    try:
        latitud = float(ubicacion["latitude"])
        longitud = float(ubicacion["longitude"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("Ubicación inválida")
    if (
        not math.isfinite(latitud)
        or not math.isfinite(longitud)
        or not (-90 <= latitud <= 90 and -180 <= longitud <= 180)
    ):
        raise ValueError("Coordenadas inválidas")
    return {
        "latitude": latitud,
        "longitude": longitud,
        "name": ubicacion.get("name"),
        "address": ubicacion.get("address"),
        "maps_url": f"https://www.google.com/maps?q={latitud},{longitud}",
    }


def procesar_mensaje(mensaje):
    remitente = mensaje.get("from")
    id_mensaje = mensaje.get("id")
    if not remitente or not id_mensaje:
        return
    if coleccion_mensajes is None:
        raise RuntimeError("Falta configurar MONGODB_URI")

    anterior = coleccion_mensajes.find_one({"_id": id_mensaje})
    if anterior:
        registrar_evento(
            "message.duplicate",
            acknowledged=anterior.get("acknowledged"),
            response_state=anterior.get("response_state"),
        )
        # Un reintento no vuelve a transcribir ni a guardar la ubicación.
        if not anterior.get("acknowledged"):
            entregar_respuesta(remitente, anterior)
        return

    tipo = mensaje.get("type")
    documento = {
        "_id": id_mensaje,
        "from_number": remitente,
        "type": tipo,
        "whatsapp_timestamp": mensaje.get("timestamp"),
        "received_at": datetime.now(timezone.utc),
        "acknowledged": False,
    }
    if tipo == "interactive" and mensaje.get("interactive", {}).get("type") == "nfm_reply":
        documento["interactive_type"] = "nfm_reply"
        try:
            datos_flow = procesar_respuesta_flow(mensaje)
        except ValueError:
            documento["reply"] = "No se pudo procesar el formulario. Intenta nuevamente."
        else:
            documento["flow_response"] = datos_flow
            documento["reply"] = crear_confirmacion_flow(datos_flow)
    elif tipo == "location":
        try:
            documento["location"] = validar_ubicacion(mensaje.get("location", {}))
        except ValueError:
            documento["reply"] = (
                "No pude leer esa ubicación. Compártela nuevamente desde Adjuntar > Ubicación."
            )
        else:
            documento["reply"] = (
                "Ubicación guardada: "
                + documento["location"]["maps_url"]
                + "\nPaso 2: envía una nota de voz. Te devolveré la transcripción."
            )
    elif tipo == "audio":
        try:
            documento["transcription"] = transcribir_audio(mensaje["audio"]["id"])
        except ErrorDeAudio as error:
            documento["reply"] = str(error)
        else:
            documento["reply"] = (
                "Transcripción guardada:\n"
                + documento["transcription"][:3500]
                + "\nPaso 3: envía una foto. El archivo de audio no se conserva en este servidor."
            )
    elif tipo in {"image", "video", "document"}:
        archivo = mensaje.get(tipo, {})
        id_archivo = archivo.get("id", "")
        if not isinstance(id_archivo, str) or not id_archivo.isdigit():
            documento["reply"] = (
                "No pude leer el archivo. Vuelve a adjuntarlo o escribe menú."
            )
        else:
            documento["media"] = {
                clave: archivo[clave]
                for clave in ("id", "mime_type", "sha256", "filename", "caption")
                if clave in archivo
            }
            siguiente_paso = {
                "image": "Paso 4: envía un video.",
                "video": "Paso 5: envía un documento PDF.",
                "document": "Paso 6: escribe enlace para probar un botón con URL.",
            }[tipo]
            contenido = {
                "id": id_archivo,
                "caption": "Archivo recibido y devuelto por el bot. " + siguiente_paso,
            }
            if tipo == "document" and archivo.get("filename"):
                contenido["filename"] = archivo["filename"]
            documento["response_payload"] = {"type": tipo, tipo: contenido}
    else:
        seleccion = flujo.leer_seleccion(mensaje)
        documento["selection"] = seleccion[:256]
        documento["response_payload"] = flujo.elegir_respuesta(
            seleccion, remitente, coleccion_mensajes
        )

    # El _id de WhatsApp impide duplicar registros si Meta reenvía un evento.
    coleccion_mensajes.update_one(
        {"_id": id_mensaje}, {"$setOnInsert": documento}, upsert=True
    )
    registrar_evento("message.saved", payload=documento)
    entregar_respuesta(remitente, coleccion_mensajes.find_one({"_id": id_mensaje}))


def entregar_respuesta(remitente, documento):
    # Reserva persistente y atómica, compartida por todos los workers/reinicios.
    # Un timeout puede ocurrir DESPUÉS de que Meta haya aceptado el mensaje.
    reserva = coleccion_mensajes.find_one_and_update(
        {
            "_id": documento["_id"],
            "acknowledged": {"$ne": True},
            "response_state": {"$exists": False},
        },
        {
            "$set": {
                "response_state": "sending",
                "response_attempted_at": datetime.now(timezone.utc),
            }
        },
    )
    if reserva is None:
        registrar_evento(
            "response.skipped",
            reason="already_attempted",
            source_message_id=documento["_id"],
        )
        return
    try:
        if documento.get("response_payload"):
            resultado = enviar_mensaje(remitente, documento["response_payload"])
        elif documento.get("request_location"):
            resultado = solicitar_ubicacion(remitente)
        else:
            resultado = enviar_texto(remitente, documento["reply"])
    except Exception as error:
        coleccion_mensajes.update_one(
            {"_id": documento["_id"]}, {"$set": {"response_state": "unknown"}}
        )
        registrar_evento("response.unknown", error_type=type(error).__name__)
        raise
    campos = {"acknowledged": True, "response_state": "sent"}
    if isinstance(resultado, dict):
        campos["whatsapp_response"] = resultado
    coleccion_mensajes.update_one({"_id": documento["_id"]}, {"$set": campos})
    registrar_evento("response.sent", source_message_id=documento["_id"])
