"""Envío y recepción del centro de atención estático de prueba."""

import json
import os
from uuid import uuid4

SERVICIOS = {
    "candado": "Gestión de candados",
    "servicio_tecnico": "Servicio técnico",
    "consulta_credito": "Consulta de crédito",
    "agendamiento": "Agendamiento",
    "encuesta": "Encuesta de satisfacción",
}


def crear_flow_atencion():
    flow_id = os.getenv("WHATSAPP_FLOW_ID", "").strip()
    modo = os.getenv("WHATSAPP_FLOW_MODE", "draft").strip().lower()
    if not flow_id.isdigit():
        raise ValueError("Configura WHATSAPP_FLOW_ID con el ID numérico de Meta")
    if modo not in {"draft", "published"}:
        raise ValueError("WHATSAPP_FLOW_MODE debe ser draft o published")

    return {
        "type": "interactive",
        "interactive": {
            "type": "flow",
            "body": {"text": "Bienvenido al centro de atención digital de Happy Pay. Utiliza únicamente datos ficticios."},
            "footer": {"text": "Happy Pay | Demostración"},
            "action": {
                "name": "flow",
                "parameters": {
                    "flow_message_version": "3",
                    "flow_id": flow_id,
                    "flow_token": uuid4().hex,
                    "flow_cta": "Abrir servicios",
                    "mode": modo,
                    "flow_action": "navigate",
                    "flow_action_payload": {"screen": "INICIO"},
                },
            },
        },
    }


def procesar_respuesta_flow(mensaje):
    interaccion = mensaje.get("interactive")
    if not isinstance(interaccion, dict) or interaccion.get("type") != "nfm_reply":
        raise ValueError("No es una respuesta de Flow")
    respuesta = interaccion.get("nfm_reply")
    if not isinstance(respuesta, dict):
        raise ValueError("Respuesta del Flow inválida")
    contenido = respuesta.get("response_json", "")
    try:
        datos = json.loads(contenido)
    except (ValueError, TypeError) as error:
        raise ValueError("Respuesta del Flow inválida") from error
    if not isinstance(datos, dict):
        raise ValueError("Formato de respuesta incorrecto")
    servicio = datos.get("servicio")
    if not isinstance(servicio, str) or servicio not in SERVICIOS:
        raise ValueError("Servicio no reconocido")
    if datos.get("modo") != "demo":
        raise ValueError("Solo se permiten solicitudes de prueba")
    return datos


def crear_confirmacion_flow(datos):
    servicio = SERVICIOS[datos["servicio"]]
    return (
        "¡Formulario recibido correctamente!\n\n"
        f"Servicio: {servicio}\n"
        "Estado: Registrado para pruebas.\n"
        "No se ejecutó ninguna operación real.\n\n"
        "Gracias por utilizar nuestro centro de atención digital Happy Pay.\n\n"
        "Escribe menú para regresar."
    )
