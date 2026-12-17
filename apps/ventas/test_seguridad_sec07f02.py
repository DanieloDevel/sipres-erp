from io import BytesIO
import json
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request
from django.test import SimpleTestCase
from apps.ventas.services import gemini_titulos as gemini


class SeguridadGeminiSEC07F02Tests(SimpleTestCase):
    def test_no_redireccion(self):
        handler = gemini._SinRedirecciones()
        req = Request("https://generativelanguage.googleapis.com/v1beta/models",
                      headers={"x-goog-api-key": "ficticia"})
        for codigo in (301, 302, 303, 307, 308):
            self.assertIsNone(handler.redirect_request(req, None, codigo, "", {},
                                                      "https://example.invalid/"))

    def test_opener_usa_handler_restringido(self):
        with patch.object(gemini, "build_opener") as opener:
            req = Request("https://generativelanguage.googleapis.com/v1beta/models")
            gemini.urlopen(req, 3)
            self.assertIsInstance(opener.call_args.args[0], gemini._SinRedirecciones)
            opener.return_value.open.assert_called_once_with(req, timeout=3)

    def test_lectura_acotada(self):
        stream = BytesIO(b" " * 100)
        with self.assertRaises(ValueError):
            gemini._leer_json_acotado(stream, 10)
        self.assertEqual(stream.tell(), 11)

    def test_solo_objeto_json(self):
        for body in (b"[]", b"null", b"1", b"{", b"\xff"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                gemini._leer_json_acotado(BytesIO(body), 100)
        self.assertEqual(gemini._leer_json_acotado(BytesIO(b'{"ok":true}'), 100), {"ok": True})

    def test_respuesta_excesiva_error_controlado(self):
        with patch.object(gemini, "_MAX_RESPUESTA", 10), patch.object(gemini, "urlopen") as abrir:
            abrir.return_value = BytesIO(b" " * 50)
            with self.assertRaises(gemini.ErrorGeminiTitulos):
                gemini._solicitar_json("https://generativelanguage.googleapis.com/v1beta/models", "ficticia", 3)

    def test_error_http_excesivo_no_expone_contenido(self):
        stream = BytesIO(b"secreto" * 100)
        error = HTTPError("https://example.invalid/", 500, "error", {}, stream)
        with patch.object(gemini, "_MAX_ERROR", 10):
            self.assertEqual(gemini._leer_error_http(error, "secreto"), ("HTTP 500", ""))
        self.assertEqual(stream.tell(), 11)

    def test_lista_modelos_malformada(self):
        with patch.object(gemini, "_solicitar_json", return_value={"models": None}):
            with self.assertRaises(gemini.ErrorGeminiTitulos):
                gemini._modelos_accesibles("ficticia", 3)

    def test_fuentes_malformadas(self):
        respuesta = {"candidates": [{"groundingMetadata": {"groundingChunks": [None, {"web": 123}, {"web": {"uri": "https://example.invalid/"}}]}}]}
        self.assertEqual(gemini._extraer_fuentes(respuesta), [{"titulo": "Fuente consultada", "url": "https://example.invalid/"}])
