from copy import deepcopy
import unittest
from unittest.mock import patch

with patch.dict("os.environ", {"MONGODB_URI": "", "PYTHON_DOTENV_DISABLED": "1"}):
    from app import recepcion
    from app.mensajeria import ErrorDeAudio


class MemoryCollection:
    def __init__(self):
        self.documents = {}

    def find_one(self, query):
        return deepcopy(self.documents.get(query["_id"]))

    def find_one_and_update(self, query, update):
        document = self.documents.get(query["_id"])
        if document is None or document.get("acknowledged") or "response_state" in document:
            return None
        previous = deepcopy(document)
        document.update(update["$set"])
        return previous

    def update_one(self, query, update, upsert=False):
        key = query["_id"]
        if key not in self.documents and upsert:
            self.documents[key] = deepcopy(update.get("$setOnInsert", {}))
        if key in self.documents:
            self.documents[key].update(update.get("$set", {}))


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.db = MemoryCollection()
        self.patches = [
            patch.object(recepcion, "coleccion_mensajes", self.db),
            patch.object(recepcion, "enviar_texto"),
            patch.object(recepcion, "solicitar_ubicacion"),
            patch.object(recepcion, "transcribir_audio", return_value="Necesito ayuda en esta dirección."),
            patch.object(recepcion, "enviar_mensaje"),
        ]
        _, self.send, self.solicitar_ubicacion, self.transcribe, self.payload = [p.start() for p in self.patches]
        for p in self.patches:
            self.addCleanup(p.stop)

    def message(self, kind, **fields):
        return {"id": "wamid.test", "from": "593000000000", "timestamp": "123", "type": kind, **fields}

    def test_text_opens_real_menu_without_storing_text_body(self):
        recepcion.procesar_mensaje(self.message("text", text={"body": "hola"}))
        self.assertEqual(self.payload.call_args.args[1]["interactive"]["type"], "button")
        self.assertNotIn("text", self.db.documents["wamid.test"])

    def test_location_saved_with_sender_and_coordinates(self):
        recepcion.procesar_mensaje(self.message("location", location={"latitude": -2.17, "longitude": -79.92, "address": "Guayaquil"}))
        saved = self.db.documents["wamid.test"]
        self.assertEqual(saved["location"]["latitude"], -2.17)
        self.assertEqual(saved["location"]["longitude"], -79.92)
        self.assertEqual(saved["location"]["address"], "Guayaquil")
        self.assertTrue(saved["acknowledged"])

    def test_invalid_coordinates_are_not_saved(self):
        for value in [91, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                recepcion.validar_ubicacion({"latitude": value, "longitude": 0})

    def test_audio_saves_only_transcript_and_duplicate_does_not_transcribe(self):
        message = self.message("audio", audio={"id": "1234", "mime_type": "audio/ogg"})
        recepcion.procesar_mensaje(message)
        recepcion.procesar_mensaje(message)
        self.transcribe.assert_called_once_with("1234")
        self.send.assert_called_once()
        saved = self.db.documents["wamid.test"]
        self.assertEqual(saved["transcription"], "Necesito ayuda en esta dirección.")
        self.assertNotIn("audio", saved)
        self.assertNotIn("media_id", saved)

    def test_uncertain_confirmation_is_not_resent_on_late_retry(self):
        message = self.message("audio", audio={"id": "1234"})
        self.send.side_effect = RuntimeError("Meta no disponible")
        with self.assertRaises(RuntimeError):
            recepcion.procesar_mensaje(message)
        self.assertFalse(self.db.documents["wamid.test"]["acknowledged"])
        self.send.side_effect = None
        recepcion.procesar_mensaje(message)
        self.transcribe.assert_called_once()
        self.assertFalse(self.db.documents["wamid.test"]["acknowledged"])
        self.assertEqual(self.db.documents["wamid.test"]["response_state"], "unknown")
        self.send.assert_called_once()

    def test_concurrent_delivery_cannot_send_a_second_response(self):
        record = {"_id": "pending", "reply": "ok", "acknowledged": False}
        self.db.documents["pending"] = deepcopy(record)
        self.send.side_effect = lambda *args: recepcion.entregar_respuesta("593000000000", record)
        recepcion.entregar_respuesta("593000000000", record)
        self.send.assert_called_once()
        self.assertEqual(self.db.documents["pending"]["response_state"], "sent")

    def test_transcription_network_failure_does_not_record_success(self):
        self.transcribe.side_effect = RuntimeError("Modelo local no disponible")
        with self.assertRaises(RuntimeError):
            recepcion.procesar_mensaje(self.message("audio", audio={"id": "1234"}))
        self.assertFalse(self.db.documents)
        self.send.assert_not_called()

    def test_unreadable_audio_explains_problem_without_transcript(self):
        self.transcribe.side_effect = ErrorDeAudio("Envía otra nota de voz.")
        recepcion.procesar_mensaje(self.message("audio", audio={"id": "1234"}))
        self.assertNotIn("transcription", self.db.documents["wamid.test"])
        self.send.assert_called_once_with("593000000000", "Envía otra nota de voz.")

    def test_media_metadata_is_saved_and_real_media_id_is_returned(self):
        for kind in ["image", "video", "document"]:
            with self.subTest(kind=kind):
                recepcion.procesar_mensaje({**self.message(kind), "id": kind, kind: {"id": "1234"}})
                self.assertNotIn(kind, self.db.documents[kind])
                self.assertEqual(self.db.documents[kind]["media"]["id"], "1234")
                self.assertEqual(self.payload.call_args.args[1][kind]["id"], "1234")
        self.transcribe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
