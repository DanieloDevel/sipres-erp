from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import TestCase, RequestFactory
from django.urls import reverse
from django.utils import timezone
from . import limites
from .models import LimiteAutenticacion


class LimitesSEC04Tests(TestCase):
    def test_contador_atomico_y_ventana_fija(self):
        k = limites.clave("test", "uno")
        v = limites.consumir(k, 2, 900)
        self.assertEqual(limites.consumir(k, 2, 900), v)
        self.assertIsNone(limites.consumir(k, 2, 900))
        self.assertEqual(LimiteAutenticacion.objects.get(pk=k).vence, v)
        limites.liberar(k, v)
        self.assertEqual(limites.consumir(k, 2, 900), v)
        LimiteAutenticacion.objects.filter(pk=k).update(vence=timezone.now()-timedelta(seconds=1))
        self.assertIsNotNone(limites.consumir(k, 2, 900))
        limites.liberar(k, v)
        self.assertEqual(LimiteAutenticacion.objects.get(pk=k).intentos, 1)

    def test_login_y_admin_comparten_limite_antes_de_autenticar(self):
        for i in range(8):
            self.client.post(reverse("accounts:login"), {"username":"SEC04_ausente","password":"incorrecta"}, HTTP_X_FORWARDED_FOR="192.0.2."+str(i+1))
        with patch("django.contrib.auth.forms.authenticate") as auth:
            for ruta in ("accounts:login", "admin:login"):
                r = self.client.post(reverse(ruta), {"username":"sec04_AUSENTE","password":"otra"}, REMOTE_ADDR="192.0.2.100")
                self.assertEqual(r.status_code, 429)
            auth.assert_not_called()

    def test_login_correcto_libera_solo_su_reserva(self):
        u = get_user_model().objects.create_user(username="sec04_valido",password="Clave#segura_2026")
        r = self.client.post(reverse("accounts:login"), {"username":u.username,"password":"Clave#segura_2026"})
        self.assertEqual(r.status_code, 302)
        k = limites.clave("login-cuenta", "id:"+str(u.pk))
        self.assertEqual(LimiteAutenticacion.objects.get(pk=k).intentos, 0)

    def test_fallo_db_no_autentica(self):
        with patch("apps.accounts.limites.reservar_login", side_effect=DatabaseError), patch("django.contrib.auth.forms.authenticate") as auth:
            r = self.client.post(reverse("accounts:login"), {"username":"x","password":"x"})
            self.assertEqual(r.status_code, 503)
            auth.assert_not_called()

    def test_recuperacion_compartida_y_no_confia_en_headers(self):
        rf = RequestFactory()
        a = rf.post("/", HTTP_X_FORWARDED_FOR="192.0.2.1")
        b = rf.post("/", HTTP_X_FORWARDED_FOR="192.0.2.2")
        self.assertEqual(limites.origen(a), limites.origen(b))
        self.assertTrue(limites.permitir_recuperacion(a,"sec04@example.com"))
        self.assertFalse(limites.permitir_recuperacion(b,"SEC04@example.com"))
