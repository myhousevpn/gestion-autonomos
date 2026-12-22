"""Escenario de varias sociedades en una cuenta e histórico de inquilinos y rentas, con el asistente de Ana.

Se ejecuta desde ``sc_mcp`` tras los territoriales. Al acabar borra la comunidad: Ana vuelve a tener un solo titular.
"""
from __future__ import annotations

from .env import YEAR
from .framework import see
from .sc_mcp import MCP, need

NIF_CB = "E12345674"


def run(u, env, P, token):
    A = P["A"]
    S = {}
    ana = MCP(u, env, token, "Ana")

    def cb(**kw):
        return lambda: {"titular_id": S["cb"], **{k: v() if callable(v) else v for k, v in kw.items()}}

    # ------------------------------------------------------------------ UAT-61
    with u.scenario("UAT-61", "Comunidad de bienes, inquilinos e histórico de rentas", "Mis sociedades",
                    "Comprobar que una misma cuenta lleva una comunidad de bienes con sus datos separados, que el "
                    "asistente no puede guardar nada sin decir a nombre de quién, y que las subidas de renta y los "
                    "inquilinos quedan en el histórico.", "Ana García (asistente)", ["Token MCP de escritura."],
                    ["Hermanos García, C.B. · Ana 50 %, Luis 50 %", "Local de la CB: 1.000 €/mes, +3 % desde julio"],
                    [("Inicio", "Crear la comunidad"), ("Crear la comunidad", "Comuneros"),
                     ("Comuneros", "Inmueble y contrato"), ("Inmueble y contrato", "Subir la renta"),
                     ("Subir la renta", "Histórico"), ("Histórico", "Borrar la comunidad"),
                     ("Borrar la comunidad", "Fin")]):
        r = ana("Crear la comunidad de bienes", "Creada, con aviso de que falta un 50 %.", "crear_titular",
                {"nombre": "Hermanos García, C.B.", "forma_juridica": "comunidad_bienes", "nif": NIF_CB,
                 "miembros": [{"nombre": "Ana García", "porcentaje": 50}]},
                verify=lambda r: (need(r["titular"]["avisos"], "No avisa del 50 % que falta"),
                                  "Creada · " + r["titular"]["avisos"][0])[1])
        S["cb"] = (r.get("titular") or {}).get("id")
        r = ana("Añadir a Luis con un 40 %", "Comunero guardado; sigue avisando de lo que falta.",
                "guardar_miembro_titular", cb(nombre="Luis García", porcentaje=40),
                verify=lambda r: (need(r["avisos"], "No avisa del 10 % que falta"), r["avisos"][0])[1])
        S["luis"] = (r.get("miembro") or {}).get("id")
        r = ana("Añadir a un comunero por error", "Guardado con el 10 %.", "guardar_miembro_titular",
                cb(nombre="Error", porcentaje=10))
        S["mal"] = (r.get("miembro") or {}).get("id")
        ana("Intentar pasar del 100 %", "Rechazado.", "guardar_miembro_titular", cb(nombre="De más", porcentaje=1),
            error="100 %")
        ana("Borrar el comunero equivocado", "Eliminado.", "eliminar_miembro_titular", cb(id=lambda: S["mal"]))
        ana("Dejar a Luis con el 50 %", "Suman el 100 %.", "guardar_miembro_titular",
            cb(id=lambda: S["luis"], porcentaje=50))
        ana("Listar los titulares", "Ana y la comunidad, con sus dos comuneros.", "listar_titulares",
            verify=lambda r: (need(len(r["titulares"]) == 2 and len(r["titulares"][1]["miembros"]) == 2,
                                   "Titulares o comuneros incorrectos"), "2 titulares; la CB tiene 2 comuneros")[1])
        ana("Cambiar el nombre de la comunidad", "Nombre actualizado.", "editar_titular",
            cb(nombre="Hermanos García Local, C.B."))
        ana("Guardar un inmueble sin decir de quién es", "Rechazado: pide titular_id.", "guardar_inmueble",
            {"nombre": "¿De quién?"}, error="titular_id")
        r = ana("Dar de alta el local de la comunidad", "Inmueble creado en la CB.", "guardar_inmueble",
                cb(nombre="Local C/ Luna 3", uso="local"))
        S["p"] = r.get("inmueble_id")
        ana("Buscar el local como Ana", "No existe: los datos están separados.", "obtener_inmueble",
            lambda: {"id": S["p"]}, error="")
        r = ana("Crear el contrato del local", "Contrato creado.", "guardar_contrato_alquiler",
                cb(inmueble_id=lambda: S["p"], arrendatario="Marta Gil", nif_arrendatario="00000000T", tipo="local",
                   fecha_contrato=f"{YEAR}-01-01", fecha_inicio=f"{YEAR}-01-01", renta_mensual=1000))
        S["lz"] = (r.get("contrato") or {}).get("id")
        r = ana("Subir la renta un 3 % desde julio", "Nueva renta: 1.030 €.", "actualizar_renta_alquiler",
                cb(contrato_id=lambda: S["lz"], desde=f"{YEAR}-07-01", porcentaje=3, motivo="acuerdo"),
                verify=lambda r: (need(r["renta_mensual"] == 1030, f"Renta {r['renta_mensual']}"), "1.030 €")[1])
        ana("Generar las rentas del año", "Seis a 1.000 € y seis a 1.030 €.", "generar_rentas_alquiler",
            cb(contrato_id=lambda: S["lz"], ejercicio=YEAR))
        ana("Ver el histórico del local", "Marta Gil, con la renta actual de 1.030 €.", "historial_inmueble",
            cb(inmueble_id=lambda: S["p"]),
            verify=lambda r: (need(r["inquilinos"][0]["renta_actual"] == 1030, "Renta actual incorrecta"),
                              "Renta actual: 1.030 €")[1])
        r = ana("Listar los inquilinos de la comunidad", "Solo Marta Gil.", "listar_inquilinos", cb(),
                verify=lambda r: (need(len(r["inquilinos"]) == 1, "Se esperaba un inquilino"), "1 inquilino")[1])
        S["t"] = (r.get("inquilinos") or [{}])[0].get("id")
        ana("Ver la ficha de la inquilina", "Su contrato en el local.", "obtener_inquilino", cb(id=lambda: S["t"]))
        ana("Intentar borrar a una inquilina con contrato", "Rechazado: forma parte del histórico.",
            "eliminar_inquilino", cb(id=lambda: S["t"]), error="contrato")
        r = ana("Crear una ficha de inquilino por error", "Ficha creada.", "guardar_inquilino", cb(nombre="Repetido"))
        S["t2"] = (r.get("inquilino") or {}).get("id")
        ana("Borrar esa ficha", "Eliminada.", "eliminar_inquilino", cb(id=lambda: S["t2"]))
        u.step("Ver «Mis sociedades» en la web", "Aparece la comunidad.",
               lambda: (env.go(A, "/sociedades/"), see(A, "Hermanos García Local, C.B."))[1], A, shot="full")
        r = ana("Registrar una subida de renta equivocada", "Guardada.", "actualizar_renta_alquiler",
                cb(contrato_id=lambda: S["lz"], desde=f"{YEAR}-10-01", renta_mensual=9999))
        S["up"] = r.get("actualizacion_id")
        ana("Deshacer esa subida", "Vuelve a regir la renta de 1.030 €.", "eliminar_actualizacion_renta",
            cb(actualizacion_id=lambda: S["up"]))
        ana("Eliminar la comunidad", "Borrada con sus datos: no tiene facturas.", "eliminar_titular", cb())
        ana("Comprobar que queda solo Ana", "Un titular.", "listar_titulares",
            verify=lambda r: (need(len(r["titulares"]) == 1, "Quedan más titulares"), "1 titular")[1])
