import datetime as dt
import decimal
import unittest
from unittest.mock import patch
import subprocess

from scripts.auditar_integridad_rc3_rc4 import (
    AuditoriaError,
    Columna,
    Fila,
    _sha,
    comparar_tabla,
    normalizar,
    validar_infraestructura,
    _docker_inspect,
)


def fila(valores):
    clave = str(valores["id"])
    return Fila(clave, _sha([valores["id"]]), valores, _sha(valores))


def inspeccion(nombre, volumen, *, puerto=None):
    enlaces = None if puerto is None else [{"HostIp": "127.0.0.1", "HostPort": str(puerto)}]
    return {
        "Name": f"/{nombre}", "Id": nombre * 4,
        "State": {"Running": True},
        "Config": {
            "Image": "mariadb:11.4",
            "Labels": ({"sipres.proposito": "ensayo-rc4-aislado"}
                       if nombre == "sipres-rc4-ensayo-migraciones" else {}),
        },
        "Mounts": [{"Type": "volume", "Name": volumen, "Destination": "/var/lib/mysql"}],
        "NetworkSettings": {"Ports": {"3306/tcp": enlaces}},
    }


class NormalizacionTests(unittest.TestCase):
    def test_normaliza_tipos_sin_perder_precision(self):
        self.assertEqual(normalizar(decimal.Decimal("10.5000")), {"decimal": "10.5"})
        self.assertEqual(
            normalizar(dt.datetime(2026, 10, 30, 12, 1, 2, 3)),
            {"datetime": "2026-10-30T12:01:02.000003"},
        )
        self.assertEqual(normalizar(b"\x00\xff"), {"base64": "AP8="})
        self.assertEqual(
            normalizar('{"b":2,"a":1}', Columna("datos", "json", "longtext", True)),
            {"json": {"a": 1, "b": 2}},
        )


class InfraestructuraTests(unittest.TestCase):
    def test_exige_volumenes_independientes_y_puerto_local_exacto(self):
        origen = inspeccion("sipres-prueba-restauracion-20261023", "vol_rc3")
        destino = inspeccion("sipres-rc4-ensayo-migraciones", "vol_rc4", puerto=13308)
        resultado = validar_infraestructura(origen, destino, "vol_rc3", "vol_rc4")
        self.assertNotEqual(
            resultado["origen"]["volumen_sha256"], resultado["destino"]["volumen_sha256"],
        )
        with self.assertRaises(AuditoriaError):
            validar_infraestructura(origen, destino, "vol_rc3", "vol_rc3")

    def test_rechaza_puerto_publico_o_equivocado(self):
        origen = inspeccion("sipres-prueba-restauracion-20261023", "vol_rc3")
        destino = inspeccion("sipres-rc4-ensayo-migraciones", "vol_rc4", puerto=13309)
        with self.assertRaises(AuditoriaError):
            validar_infraestructura(origen, destino, "vol_rc3", "vol_rc4")


    def test_exige_imagen_y_etiqueta_rc4(self):
        origen = inspeccion("sipres-prueba-restauracion-20261023", "vol_rc3")
        destino = inspeccion("sipres-rc4-ensayo-migraciones", "vol_rc4", puerto=13308)
        destino["Config"]["Labels"] = {}
        with self.assertRaises(AuditoriaError):
            validar_infraestructura(origen, destino, "vol_rc3", "vol_rc4")
        destino["Config"]["Labels"] = {"sipres.proposito": "ensayo-rc4-aislado"}
        destino["Config"]["Image"] = "otro:latest"
        with self.assertRaises(AuditoriaError):
            validar_infraestructura(origen, destino, "vol_rc3", "vol_rc4")

    def test_rechaza_publicacion_adicional_del_destino(self):
        origen = inspeccion("sipres-prueba-restauracion-20261023", "vol_rc3")
        destino = inspeccion("sipres-rc4-ensayo-migraciones", "vol_rc4", puerto=13308)
        destino["NetworkSettings"]["Ports"]["3306/tcp"].append(
            {"HostIp": "0.0.0.0", "HostPort": "13309"}
        )
        with self.assertRaises(AuditoriaError):
            validar_infraestructura(origen, destino, "vol_rc3", "vol_rc4")

    @patch("scripts.auditar_integridad_rc3_rc4.subprocess.run")
    def test_inspeccion_reintenta_sudo_solo_si_permiso_denegado(self, ejecutar):
        import json
        datos = inspeccion("sipres-rc4-ensayo-migraciones", "vol_rc4", puerto=13308)
        ejecutar.side_effect = [
            subprocess.CompletedProcess([], 1, "", "permission denied while connecting docker.sock"),
            subprocess.CompletedProcess([], 0, json.dumps([datos]), ""),
        ]
        resultado = _docker_inspect("sipres-rc4-ensayo-migraciones")
        self.assertEqual(resultado["Name"], "/sipres-rc4-ensayo-migraciones")
        self.assertEqual(ejecutar.call_args_list[1].args[0][:3], ["sudo", "-n", "docker"])



class ComparacionTests(unittest.TestCase):
    def test_identifica_fila_y_columnas_modificadas_sin_exponer_valores(self):
        origen = {"1": fila({"id": 1, "nombre": "original"})}
        destino = {"1": fila({"id": 1, "nombre": "alterado"})}
        resultado = comparar_tabla("ventas_cliente", origen, destino)
        self.assertEqual(resultado["modificados"][0]["columnas"], ["nombre"])
        self.assertNotIn("original", str(resultado))
        self.assertNotIn("alterado", str(resultado))

    def test_admite_solo_cambio_documentado_del_modulo_compras(self):
        origen = {"18": fila({
            "id": 18, "clave": "COMPRAS", "url_name": "", "actualizado_en": "antes",
            "activo": True,
        })}
        destino = {"18": fila({
            "id": 18, "clave": "COMPRAS", "url_name": "compras:index", "actualizado_en": "despues",
            "activo": True,
        })}
        resultado = comparar_tabla("sistema_modulosistema", origen, destino)
        self.assertEqual(len(resultado["cambios_esperados"]), 1)
        destino["18"] = fila({
            "id": 18, "clave": "COMPRAS", "url_name": "compras:index",
            "actualizado_en": "despues", "activo": False,
        })
        resultado = comparar_tabla("sistema_modulosistema", origen, destino)
        self.assertEqual(len(resultado["modificados"]), 1)


if __name__ == "__main__":
    unittest.main()
