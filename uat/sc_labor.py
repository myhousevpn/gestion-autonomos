"""Escenarios de personal y nóminas, territorios forales (TicketBAI y Navarra) y fuentes oficiales.

Se ejecutan desde ``sc_mcp`` antes de la comprobación de cobertura (UAT-47), con el token de escritura de Ana.
"""
from __future__ import annotations

import base64
import re

from .env import YEAR
from .framework import CheckFailed, expect_flash, fill, see, submit
from .sc_mcp import MCP, need


def _get(env, u, page, path, kind="pdf") -> str:
    r = page.request.get(env.base + path)
    u.hit(env.base + path.split("?")[0], "GET")
    body = r.body()
    if not r.ok:
        raise CheckFailed(f"{path} → {r.status}")
    if kind == "pdf" and not body.startswith(b"%PDF-"):
        raise CheckFailed("No es un PDF")
    if kind == "xml" and not body.lstrip().startswith(b"<?xml"):
        raise CheckFailed("No es un XML")
    if kind == "csv" and b";" not in body:
        raise CheckFailed("No es un CSV")
    return f"{path.split('/')[-1].split('?')[0]} ({len(body):,} bytes)".replace(",", "."), body


def _pdf_b64(prefix):
    """Verificación de una descarga MCP en PDF: Base64 válido, PDF real y nombre esperado."""
    def check(r):
        data = base64.b64decode(r["contenido_base64"])
        need(data[:5] == b"%PDF-" and r["nombre_fichero"].startswith(prefix), f"PDF no válido: {r['nombre_fichero']}")
        return f"{r['nombre_fichero']} ({len(data):,} bytes) en Base64".replace(",", ".")
    return check


def _click(page, selector):
    page.locator(selector).first.click()
    page.wait_for_load_state("networkidle")


def run(u, env, P, token):
    A = P["A"]
    S = {}
    ana = MCP(u, env, token, "Ana")

    # ------------------------------------------------------------------ UAT-51
    with u.scenario("UAT-51", "Repositorio de fuentes oficiales", "Fuentes oficiales",
                    "Comprobar que cada regla, importe o formato de la app tiene su fuente oficial (BOE, AEAT, "
                    "Seguridad Social, SEPE, Haciendas Forales) con enlace, y que se puede consultar en la web, al pie "
                    "de cada pantalla y desde el asistente de IA.", "Ana García (autónoma)",
                    ["Sesión iniciada.", "Token MCP de escritura."], ["Búsquedas: «nominas», «TicketBAI», «SMI»"],
                    [("Inicio", "Fuentes oficiales"), ("Fuentes oficiales", "Filtrar por tema"),
                     ("Filtrar por tema", "Buscar por palabra y territorio"), ("Buscar por palabra y territorio", "Ficha de la fuente"),
                     ("Ficha de la fuente", "Base legal en las pantallas"), ("Base legal en las pantallas", "Asistente IA: fuentes_oficiales"),
                     ("Asistente IA: fuentes_oficiales", "Fin")]):
        u.step("Abrir Fuentes oficiales", "Lista de normas agrupadas por tema con su enlace oficial.",
               lambda: (env.go(A, "/fuentes/"), see(A, "Fuentes oficiales", "Estatuto de los Trabajadores",
                                                    "TicketBAI"))[1], A)
        u.step("Filtrar el tema Nóminas", "Orden de cotización, SMI y algoritmo de retenciones.",
               lambda: (env.go(A, "/fuentes/?area=nominas"), see(A, "PJC/297/2026", "Algoritmo"))[1], A)
        u.step("Buscar «TicketBAI» en Gipuzkoa", "Política de firma y envío de Gipuzkoa.",
               lambda: (env.go(A, "/fuentes/?q=TicketBAI&ambito=Gipuzkoa"), see(A, "Gipuzkoa", "firma"))[1], A)
        u.step("Abrir la ficha del SMI de 2027", "Norma, organismo, fecha, enlace y qué toma la app.",
               lambda: (env.go(A, "/fuentes/smi-2027"), see(A, "1013/2026"))[1], A)
        ana("Preguntar al asistente de dónde sale el SMI", "Fuentes con enlace al BOE.", "fuentes_oficiales",
            {"buscar": "salario mínimo"},
            verify=lambda r: (need(r["total"] >= 2 and all(f["url"].startswith("https://") for f in r["fuentes"]),
                                   "Sin fuentes"), f"{r['total']} fuentes, todas con enlace https")[1])

    # ------------------------------------------------------------------ UAT-52
    with u.scenario("UAT-52", "Contratar a un trabajador: alta, modelo 145 y contrato", "Personal y nóminas",
                    "Comprobar que la autónoma da de alta a un trabajador con su modelo 145, que la app rechaza un "
                    "contrato por debajo del SMI o un temporal sin causa, crea el contrato con su código SEPE y su "
                    "PDF, y que el asistente hace lo mismo.", "Ana García (autónoma con empleados)",
                    ["Perfil fiscal completo."],
                    ["Luis Pérez Gómez · 00000000T · nacido en 1990 · un hijo de 2020",
                     f"Contrato indefinido desde 01/01/{YEAR}: 25.000 € en 14 pagas, grupo 5",
                     "Marta Ruiz · 00000001R (por el asistente) · temporal por producción"],
                    [("Inicio", "Trámites laborales"), ("Trámites laborales", "Nuevo trabajador + modelo 145"),
                     ("Nuevo trabajador + modelo 145", "Contrato"), ("Contrato", "¿Cumple SMI y causa?"),
                     ("¿Cumple SMI y causa?", "Error explicado", "No"), ("Error explicado", "Contrato"),
                     ("¿Cumple SMI y causa?", "Contrato guardado + código SEPE", "Sí"),
                     ("Contrato guardado + código SEPE", "PDF del contrato"), ("PDF del contrato", "Alta SS y Contrat@"),
                     ("Alta SS y Contrat@", "Fin")]):
        u.step("Abrir Personal y nóminas → Trámites laborales", "Pasos antes de contratar, al contratar, cada mes "
               "y al terminar, con enlaces oficiales, y tabla de contratos.",
               lambda: (env.go(A, "/personal/tramites"), see(A, "Antes de contratar", "Contrat@", "Sustitución"))[1], A,
               shot="full")

        def new_emp():
            env.go(A, "/personal/trabajador/nuevo")
            fill(A, {"first_name": "Luis", "last_names": "Pérez Gómez", "nif": "00000000T", "naf": "281234567890",
                     "birth_date": "1990-05-01", "postal_code": "28013", "city": "Madrid", "iban": "ES9121000418450200051332",
                     "situacion_familiar": "3", "desc_anio_0": "2020", "modelo145_fecha": f"{YEAR}-01-02"})
            submit(A, "Guardar")
            S["emp"] = int(re.search(r"/trabajador/(\d+)", A.url).group(1))
            return expect_flash(A, "Trabajador guardado")
        u.step("Dar de alta a Luis con los datos de su modelo 145", "Trabajador guardado.", new_emp, A)

        def contract(salary, tipo="indefinido", causa="", end="", expect="Contrato guardado"):
            def f():
                env.go(A, f"/personal/trabajador/{S['emp']}/contrato/nuevo")
                fill(A, {"tipo": tipo, "start_date": f"{YEAR}-01-01", "end_date": end, "causa": causa,
                         "puesto": "Técnico de soporte", "categoria": "Oficial administrativo", "grupo_cotizacion": "5",
                         "convenio": "Oficinas y despachos de Madrid", "salario_bruto_anual": salary,
                         "num_pagas": "14", "horario": "L-V 9:00-17:00", "ss_alta_at": f"{YEAR}-01-01",
                         "communicated_at": f"{YEAR}-01-05"})
                submit(A, "Guardar contrato")
                return expect_flash(A, expect)
            return f
        u.step("Intentar un contrato de 12.000 € a jornada completa", "Error: inferior al SMI.",
               contract("12000", expect="SMI"), A)
        u.step("Intentar un temporal por producción sin causa", "Error: falta la causa (art. 15 ET).",
               contract("20000", "temporal_produccion", "", f"{YEAR}-03-31", "causa"), A)
        u.step("Crear el contrato indefinido de 25.000 € en 14 pagas", "Contrato guardado con código SEPE 100.",
               contract("25000"), A)
        u.step("Ver la ficha del trabajador", "Contrato vigente 100 · Indefinido ordinario.",
               lambda: (env.go(A, f"/personal/trabajador/{S['emp']}"), see(A, "100 · Indefinido", "Vigente"))[1], A)

        def cpdf():
            cid = int(re.search(r"/contrato/(\d+)/pdf", A.locator("a[href*='/contrato/'][href$='/pdf']").first
                                .get_attribute("href")).group(1))
            S["contract"] = cid
            return _get(env, u, A, f"/personal/contrato/{cid}/pdf")[0]
        u.step("Descargar el contrato en PDF para firmarlo", "PDF con las cláusulas del art. 8.5 ET.", cpdf, A)
        ana("Pedir el contrato en PDF al asistente para enviarlo", "PDF completo en Base64.",
            "descargar_contrato_laboral_pdf", lambda: {"id": S["contract"]}, verify=_pdf_b64("contrato-00000000T"))
        ana("Consultar los tipos de contrato y el SMI", "Modalidades con código SEPE, SMI y base máxima.",
            "tipos_contrato_laboral", {"anio": YEAR},
            verify=lambda r: (need(r["smi"]["anual"] == 17094.0, "SMI incorrecto"), "SMI 2026: 17.094 €/año")[1])
        e2 = ana("Dar de alta a Marta por el asistente", "Trabajadora guardada.", "guardar_trabajador",
                 {"nombre": "Marta", "apellidos": "Ruiz Sanz", "nif": "00000001R", "fecha_nacimiento": "1998-09-10",
                  "situacion_familiar": 3})
        S["emp2"] = (e2.get("trabajador") or {}).get("id")
        c2 = ana("Crear su contrato temporal por producción con causa", "Contrato 402 guardado.", "guardar_contrato_laboral",
                 lambda: {"trabajador_id": S["emp2"], "tipo": "temporal_produccion", "inicio": f"{YEAR}-01-15",
                          "fin": f"{YEAR}-04-15", "causa": "Pedido extraordinario de la campaña de invierno",
                          "salario_bruto_anual": 18000, "num_pagas": 12, "grupo_cotizacion": 7,
                          "convenio": "Oficinas y despachos de Madrid", "alta_ss": f"{YEAR}-01-15",
                          "comunicado_sepe": f"{YEAR}-01-16"},
                 verify=lambda r: (need(r["contrato"]["clave_sepe"] == "402", "Código SEPE"), "Código SEPE 402")[1])
        S["contract2"] = (c2.get("contrato") or {}).get("id")
        ana("Ver la ficha de Marta", "Datos, 145 y contrato.", "obtener_trabajador", lambda: {"id": S["emp2"]})
        ana("Resumen del personal", "2 trabajadores activos.", "resumen_personal", {},
            verify=lambda r: (need(r["activos"] == 2, f"Activos: {r['activos']}"), "2 trabajadores activos")[1])

    # ------------------------------------------------------------------ UAT-53
    with u.scenario("UAT-53", "Nóminas del mes, seguros sociales, 111 y contabilidad", "Personal y nóminas",
                    "Comprobar que las nóminas se calculan con las bases y tipos oficiales y el algoritmo de la AEAT, "
                    "que se pueden ajustar, confirmar y pagar, que el recibo de salarios sale en PDF y que alimentan "
                    "los seguros sociales, el 111 y la contabilidad.", "Ana García",
                    ["UAT-52: dos contratos vigentes."],
                    [f"Nóminas de enero, febrero y marzo de {YEAR}", "Incentivo de 150 € en enero para Luis"],
                    [("Inicio", "Calcular nóminas del mes"), ("Calcular nóminas del mes", "Revisar y ajustar variables"),
                     ("Revisar y ajustar variables", "Confirmar"), ("Confirmar", "Pagar"),
                     ("Pagar", "Recibo de salarios PDF"), ("Confirmar", "Seguros sociales del mes"),
                     ("Confirmar", "Modelo 111"), ("Confirmar", "Asientos 640/642/4751/476/465"),
                     ("Seguros sociales del mes", "Registrar pago"), ("Registrar pago", "Fin"),
                     ("Modelo 111", "Fin"), ("Asientos 640/642/4751/476/465", "Fin")]):
        def gen(month):
            def f():
                env.go(A, f"/personal/nominas?anio={YEAR}&mes={month}")
                submit(A, "Calcular nóminas del mes")
                return expect_flash(A, "calculada") + " · " + see(A, "Luis Pérez Gómez")
            return f
        u.step("Calcular las nóminas de enero", "Nóminas en borrador de Luis y Marta.", gen(1), A)

        def open_luis():
            A.locator("tr:has-text('Luis Pérez Gómez')").first.click()
            A.wait_for_load_state("networkidle")
            S["slip"] = int(re.search(r"/nomina/(\d+)", A.url).group(1))
            return see(A, "Contingencias comunes (4,70 %)", "Retención IRPF", "Cómo se ha calculado el IRPF")
        u.step("Abrir la nómina de Luis", "Devengos, cotizaciones, IRPF con sus pasos y coste empresa.", open_luis, A,
               shot="full")

        def incent():
            fill(A, {"incentivos": "150"})
            _click(A, "button[value='recalcular']")
            return expect_flash(A, "recalculada") + " · " + see(A, "Incentivos")
        u.step("Añadir un incentivo de 150 € y recalcular", "Nómina recalculada con el incentivo.", incent, A)
        u.step("Confirmar la nómina", "Confirmada: cuenta para 111, 190 y contabilidad.",
               lambda: (_click(A, "button[value='confirmada']"), expect_flash(A, "confirmada"))[1], A)

        def pay():
            fill(A, {"fecha_pago": f"{YEAR}-01-30"})
            _click(A, "button[value='pagada']")
            return expect_flash(A, "pagada")
        u.step("Marcarla pagada el 30 de enero", "Nómina pagada.", pay, A)
        u.step("Descargar el recibo de salarios", "PDF con el formato de la Orden ESS/2098/2014.",
               lambda: _get(env, u, A, f"/personal/nomina/{S['slip']}/pdf")[0], A)
        ana("Pedir el recibo de salarios al asistente", "PDF del recibo en Base64, listo para adjuntar.",
            "descargar_nomina_pdf", lambda: {"id": S["slip"]}, verify=_pdf_b64(f"nomina-{YEAR}-01-00000000T"))
        ana("Calcular las nóminas de febrero con el asistente", "Dos nóminas en borrador.", "calcular_nominas",
            {"anio": YEAR, "mes": 2},
            verify=lambda r: (S.__setitem__("feb", [n["id"] for n in r["nominas"]]),
                              need(len(r["nominas"]) == 2, "Faltan nóminas"), "2 nóminas en borrador")[2])
        ana("Añadir horas extra a la primera", "Recalculada con horas extra.", "ajustar_nomina",
            lambda: {"id": S["feb"][0], "horas_extra": 80})
        for i in (0, 1):
            ana(f"Confirmar la nómina {i + 1} de febrero", "Confirmada.", "cambiar_estado_nomina",
                lambda i=i: {"id": S["feb"][i], "estado": "confirmada"})
        u.step("Calcular y confirmar en la web las de marzo", "Nóminas de marzo calculadas.", gen(3), A)

        def confirm_march():
            for _ in range(2):
                env.go(A, f"/personal/nominas?anio={YEAR}&mes=3")
                row = A.locator("tr:has-text('borrador')").first
                if not row.count():
                    break
                row.click()
                A.wait_for_load_state("networkidle")
                _click(A, "button[value='confirmada']")
            env.go(A, f"/personal/nominas?anio={YEAR}&mes=3")
            return see(A, "confirmada", absent=("borrador",))
        u.step("Confirmar las nóminas de marzo", "Todas confirmadas.", confirm_march, A)
        ana("Ver la lista de nóminas de marzo", "Totales del mes.", "listar_nominas", {"anio": YEAR, "mes": 3})
        ana("Ver una nómina con su detalle", "Detalle y cálculo del IRPF.", "obtener_nomina", lambda: {"id": S["feb"][0]})
        ana("Simular el coste de contratar a alguien por 22.000 €", "Neto, IRPF y coste empresa.", "simular_nomina",
            {"anio": YEAR, "mes": 3, "salario_bruto_anual": 22000})
        ana("Calcular la retención de 25.000 € (soltero, sin hijos)", "14,09 % con el algoritmo oficial.",
            "calcular_retencion_irpf", {"anio": YEAR, "retribucion_anual": 25000, "cotizaciones_anuales": 1625},
            verify=lambda r: (need(r["tipo"] == 14.09, f"Tipo {r['tipo']}"), "Tipo 14,09 %")[1])
        dr = ana("Calcular abril (borrador) para probar el borrado", "Borradores de abril.", "calcular_nominas",
                 {"anio": YEAR, "mes": 4})
        S["apr"] = {n["trabajador"]: n["id"] for n in dr.get("nominas", [])}
        ana("Borrar el borrador de abril de Marta", "Eliminada.", "eliminar_nomina",
            lambda: {"id": S["apr"]["Marta Ruiz Sanz"]})

        def baja():
            env.go(A, f"/personal/nomina/{S['apr']['Luis Pérez Gómez']}")
            fill(A, {"it_inicio": f"{YEAR}-04-06", "it_fin": f"{YEAR}-04-30", "it_tipo": "comun"})
            _click(A, "button[value='recalcular']")
            return expect_flash(A, "recalculada") + " · " + see(A, "a cargo de la empresa", "pago delegado",
                                                               "primeros días")
        u.step("Registrar una baja médica de Luis del 6 al 30 de abril", "Días 1-3 sin prestación, 4-15 al "
               "60 % a cargo de la empresa y desde el 16 en pago delegado; la base de cotización no baja.", baja, A,
               shot="full")
        u.step("Ver los seguros sociales de marzo", "Cuotas de trabajadores y empresa y vencimiento 30/04.",
               lambda: (env.go(A, f"/personal/seguros-sociales?anio={YEAR}&mes=3"),
                        see(A, "Total a pagar", f"{YEAR}-04-30"))[1], A)

        def ss_pay():
            fill(A, {"fecha": f"{YEAR}-04-30", "referencia": "RLC 03"})
            submit(A, "Registrar pago")
            return expect_flash(A, "Pago de los seguros sociales")
        u.step("Registrar el pago de los seguros sociales de marzo", "Pago registrado (asiento 476 a 572).", ss_pay, A)
        ana("Consultar los seguros sociales de enero", "Total y vencimiento.", "seguros_sociales_trabajadores",
            {"anio": YEAR, "mes": 1})
        ana("Registrar el pago de enero", "Pagado.", "registrar_pago_seguros_sociales",
            {"anio": YEAR, "mes": 1, "fecha_pago": f"{YEAR}-02-27"})
        u.step("Ver el modelo 111 del primer trimestre", "Rendimientos del trabajo tomados de las nóminas.",
               lambda: (env.go(A, f"/modelos/111?ejercicio={YEAR}&periodo=1T"), see(A, "nóminas confirmadas"))[1], A,
               shot="full")
        def books():
            env.go(A, f"/contabilidad/asientos?ejercicio={YEAR}&tipo=nomina")
            return see(A, "Nómina 01/" + str(YEAR), "Pago de seguros sociales")
        u.step("Ver los asientos de nómina en la contabilidad", "Asientos de devengo, pago y seguros sociales "
               "generados solos.", books, A, shot="full")

    # ------------------------------------------------------------------ UAT-54
    with u.scenario("UAT-54", "Registro de jornada, finiquito y certificado de retenciones", "Personal y nóminas",
                    "Comprobar el registro diario de jornada con exportación, el cálculo y la extinción de un "
                    "contrato con su finiquito e indemnización, el certificado de retenciones y el 190 con clave A.",
                    "Ana García", ["UAT-53: nóminas confirmadas."],
                    [f"Fichaje 02/03/{YEAR} de 9:00 a 17:30 con 30 min de pausa",
                     f"Fin del contrato temporal de Marta el 15/04/{YEAR}"],
                    [("Inicio", "Fichar"), ("Fichar", "Resumen y CSV"), ("Resumen y CSV", "Extinguir contrato"),
                     ("Extinguir contrato", "Calcular finiquito"), ("Calcular finiquito", "¿Conforme?"),
                     ("¿Conforme?", "Extinguir + nóminas de liquidación", "Sí"), ("¿Conforme?", "Fin", "No"),
                     ("Extinguir + nóminas de liquidación", "PDF finiquito"), ("PDF finiquito", "Certificado y 190"),
                     ("Certificado y 190", "Fin")]):
        def fichar():
            env.go(A, f"/personal/jornada?anio={YEAR}&mes=3")
            fill(A, {"trabajador": str(S["emp"]), "dia": f"{YEAR}-03-02", "entrada": "09:00", "salida": "17:30",
                     "pausa": "30"})
            submit(A, "Fichar")
            return expect_flash(A, "Registro de jornada guardado") + " · " + see(A, "8,00")
        u.step("Fichar la jornada de Luis del 2 de marzo", "Registro guardado: 8 horas.", fichar, A)
        u.step("Exportar el registro del mes en CSV", "CSV con día, entrada, salida, pausa y horas.",
               lambda: _get(env, u, A, f"/personal/jornada?anio={YEAR}&mes=3&formato=csv", "csv")[0], A)
        t = ana("Fichar por el asistente", "Registro guardado.", "fichar_jornada",
                lambda: {"trabajador_id": S["emp2"], "dia": f"{YEAR}-03-03", "entrada": "08:00", "salida": "15:00"})
        S["te"] = t.get("id")
        ana("Ver el resumen de jornada de marzo", "Horas por trabajador.", "resumen_jornada", {"anio": YEAR, "mes": 3})
        ana("Anular el fichaje de prueba con su motivo", "Anulado (no se borra: queda con el motivo).",
            "anular_fichaje", lambda: {"id": S["te"], "motivo": "Fichaje de prueba"})

        def calc_end():
            env.go(A, f"/personal/contrato/{S['contract2']}/extinguir")
            fill(A, {"fecha": f"{YEAR}-04-15", "causa": "fin_contrato", "vacaciones_disfrutadas": "0"})
            _click(A, "button[value='calcular']")
            return see(A, "Fin de contrato temporal", "Indemnización", "Vacaciones no disfrutadas")
        u.step("Calcular el finiquito de Marta (fin de contrato)", "Vacaciones pendientes e indemnización de 12 días "
               "por año.", calc_end, A, shot="full")

        def confirm_end():
            A.locator("button[value='confirmar']").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "Contrato extinguido")
        u.step("Extinguir el contrato", "Contrato extinguido; nómina del mes y de liquidación generadas.",
               confirm_end, A)
        u.step("Descargar el documento de finiquito", "PDF de liquidación y finiquito.",
               lambda: _get(env, u, A, f"/personal/contrato/{S['contract2']}/finiquito.pdf")[0], A)
        ana("Pedir el finiquito en PDF al asistente", "PDF del finiquito en Base64.", "descargar_finiquito_pdf",
            lambda: {"id": S["contract2"]}, verify=_pdf_b64("finiquito-00000001R"))
        ana("Simular el despido objetivo de Luis (sin extinguir)", "Finiquito calculado; el contrato sigue vigente.",
            "extinguir_contrato_laboral", lambda: {"id": S["contract"], "fecha_baja": f"{YEAR}-12-31",
                                           "causa": "despido_objetivo", "vacaciones_disfrutadas": 22},
            verify=lambda r: (need(r["simulacion"] and r["finiquito"]["indemnizacion"] > 0, "Sin indemnización"),
                              f"Indemnización {r['finiquito']['indemnizacion']} € (simulación)")[1])
        u.step("Descargar el certificado de retenciones de Luis", "PDF del certificado anual.",
               lambda: _get(env, u, A, f"/personal/trabajador/{S['emp']}/certificado/{YEAR}.pdf")[0], A)
        ana("Pedir los datos del certificado al asistente", "Rendimientos, retenciones y gastos deducibles.",
            "certificado_retenciones", lambda: {"trabajador_id": S["emp"], "anio": YEAR})
        ana("Pedir el certificado de retenciones en PDF", "PDF del certificado en Base64.",
            "descargar_certificado_retenciones_pdf", lambda: {"trabajador_id": S["emp"], "anio": YEAR},
            verify=_pdf_b64(f"certificado-retenciones-{YEAR}-00000000T"))
        u.step("Ver el modelo 190 con los trabajadores", "Perceptores con clave A tomados de las nóminas.",
               lambda: (env.go(A, f"/modelos/190?ejercicio={YEAR}&periodo=0A"), see(A, "clave A"))[1], A, shot="full")
        ana("Consultar los trámites laborales", "Pasos con enlaces oficiales.", "tramites_laborales", {})
        e3 = ana("Dar de alta un trabajador de prueba", "Guardado.", "guardar_trabajador",
                 {"nombre": "Prueba", "apellidos": "Borrar", "nif": "00000002W"})
        ana("Eliminar el trabajador de prueba (sin nóminas)", "Eliminado.", "eliminar_trabajador",
            lambda: {"id": (e3.get("trabajador") or {}).get("id")})
        ana("Intentar eliminar a Luis (tiene nóminas)", "Rechazado: hay que conservarlas.", "eliminar_trabajador",
            lambda: {"id": S["emp"]}, error="conservar")

    # ------------------------------------------------------------------ UAT-55
    with u.scenario("UAT-55", "País Vasco: TicketBAI en Gipuzkoa", "Hacienda Foral",
                    "Comprobar que, al tributar en Gipuzkoa, cada factura genera un fichero TicketBAI firmado "
                    "(XAdES con la política de Gipuzkoa), encadenado, con identificador TBAI y QR en el PDF; que las "
                    "anulaciones generan su fichero; que se ven los modelos y plazos forales y el pago fraccionado, y "
                    "que el envío exige el permiso del usuario.", "Ana García (pasa a tributar en Gipuzkoa)",
                    ["Certificado de firma de pruebas configurado en el servidor."],
                    ["Territorio: Gipuzkoa · licencia TBAIGIPRE00000001 · rendimiento penúltimo año 30.000 €",
                     "Factura de 500 € + IVA a Acme Soluciones SL"],
                    [("Inicio", "Hacienda Foral y TicketBAI"), ("Hacienda Foral y TicketBAI", "Elegir Gipuzkoa + licencia"),
                     ("Elegir Gipuzkoa + licencia", "Emitir factura"), ("Emitir factura", "Fichero TicketBAI firmado"),
                     ("Fichero TicketBAI firmado", "QR y código TBAI en el PDF"),
                     ("Fichero TicketBAI firmado", "Cadena íntegra"), ("Cadena íntegra", "Anular → fichero de anulación"),
                     ("Anular → fichero de anulación", "¿Enviar?"), ("¿Enviar?", "Pide permiso al usuario", "Asistente"),
                     ("Pide permiso al usuario", "Fin")]):
        def to_gipuzkoa():
            env.go(A, "/foral/")
            fill(A, {"territorio": "gipuzkoa"})
            submit(A, "Guardar")
            fill(A, {"rendimiento_penultimo": "30000", "licencia": "TBAIGIPRE00000001", "nif_desarrollador": "12345678Z",
                     "entorno": "pruebas"})
            submit(A, "Guardar")
            return expect_flash(A, "Datos forales guardados") + " · " + see(A, "Hacienda Foral de Gipuzkoa", "1.500,00")
        u.step("Elegir Gipuzkoa y guardar la licencia TicketBAI", "Modelos forales, plazos y pago fraccionado "
               "(5 % de 30.000 € = 1.500 €).", to_gipuzkoa, A, shot="full")
        ct = ana("Buscar a Acme", "Contacto encontrado.", "listar_contactos", {"texto": "Acme"})
        S["acme"] = ((ct.get("contactos") or [{}])[0]).get("id")
        inv = ana("Emitir una factura en Gipuzkoa", "Factura emitida.", "crear_factura",
                  lambda: {"tipo": "emitida", "contacto_id": S["acme"], "emitir": True,
                           "lineas": [{"descripcion": "Soporte informático", "cantidad": 1, "precio": 500, "iva_pct": 21}]})
        S["tinv"] = (inv.get("factura") or {}).get("id")
        reg = ana("Ver su fichero TicketBAI", "Firmado, con código TBAI de 39 caracteres y QR.", "listar_ticketbai",
                  lambda: {"factura_id": S["tinv"], "con_xml": True},
                  verify=lambda r: (need(r["registros"][0]["firmado"] and len(r["registros"][0]["tbai"]) == 39,
                                         "Sin firma"), need("SignaturePolicyIdentifier" in r["registros"][0]["xml"],
                                                            "Sin política"),
                                    f"{r['registros'][0]['tbai']} · cadena {'íntegra' if r['cadena']['ok'] else 'rota'}")[2])
        S["trec"] = ((reg.get("registros") or [{}])[0]).get("id")
        u.step("Ver el fichero en la página de TicketBAI", "Registro con su código TBAI y la cadena íntegra.",
               lambda: (env.go(A, "/foral/"), see(A, "Cadena íntegra", "TBAI-12345678Z"))[1], A, shot="full")
        u.step("Descargar el XML TicketBAI", "Fichero XML firmado.",
               lambda: _get(env, u, A, f"/foral/registro/{S['trec']}.xml", "xml")[0], A)

        def pdf_qr():
            _, body = _get(env, u, A, f"/facturas/{S['tinv']}/pdf")
            from io import BytesIO

            from pypdf import PdfReader
            text = " ".join(p.extract_text() or "" for p in PdfReader(BytesIO(body)).pages)
            need("TicketBAI" in text and "TBAI-12345678Z" in text, "El PDF no lleva el QR TicketBAI")
            return "El PDF de la factura lleva el QR y el código TBAI"
        u.step("Comprobar el QR TicketBAI en el PDF de la factura", "QR y código TBAI impresos.", pdf_qr, A)
        ana("Anular la factura", "Anulada; se genera el fichero de anulación.", "anular_factura",
            lambda: {"id": S["tinv"]})
        ana("Comprobar el fichero de anulación", "Fichero de anulación firmado.", "listar_ticketbai",
            lambda: {"factura_id": S["tinv"]},
            verify=lambda r: (need(any(x["tipo"] == "anulacion" for x in r["registros"]), "Sin anulación"),
                              "Alta y anulación registradas")[1])
        ana("Pedir el resumen foral al asistente", "Gipuzkoa, modelos, plazos y pago fraccionado.", "resumen_foral", {})
        ana("Plazos forales de Bizkaia", "Calendario orientativo con LROE.", "plazos_forales",
            {"territorio": "bizkaia", "anio": YEAR})
        ana("Enviar a la Hacienda Foral sin el permiso del usuario", "Rechazado: necesita el «sí» del usuario.",
            "enviar_ticketbai", {}, error="usuario_ha_confirmado")
        u.step("Ver el calendario foral del año", "Modelos 300/303, 110, 130… con sus plazos.",
               lambda: (env.go(A, f"/foral/plazos?anio={YEAR}"), see(A, "Plazos orientativos", "130"))[1], A)

    # ------------------------------------------------------------------ UAT-56
    with u.scenario("UAT-56", "Navarra: registro encadenado y vuelta a territorio común", "Hacienda Foral",
                    "Comprobar que en Navarra cada factura deja una huella encadenada (NaTicket no está regulado aún), "
                    "que se ven los modelos navarros (F69…) y que se puede volver al territorio común.",
                    "Ana García", ["UAT-55."], ["Territorio: Navarra · factura de 200 € + IVA"],
                    [("Inicio", "Cambiar a Navarra"), ("Cambiar a Navarra", "Emitir factura"),
                     ("Emitir factura", "Huella encadenada"), ("Huella encadenada", "Volver a territorio común"),
                     ("Volver a territorio común", "Fin")]):
        ana("Cambiar a Navarra con el asistente", "Territorio Navarra.", "configurar_territorio", {"territorio": "navarra"},
            verify=lambda r: (need(r["navarra"], "No es Navarra"), "Territorio: Navarra")[1])
        nav = ana("Emitir una factura en Navarra", "Factura emitida.", "crear_factura",
                  lambda: {"tipo": "emitida", "contacto_id": S["acme"], "emitir": True,
                           "lineas": [{"descripcion": "Mantenimiento", "cantidad": 1, "precio": 200, "iva_pct": 21}]})
        S["ninv"] = (nav.get("factura") or {}).get("id")
        u.step("Ver la huella encadenada en la web", "Registro con huella y cadena íntegra; aviso de NaTicket.",
               lambda: (env.go(A, "/foral/"), see(A, "Hacienda Foral de Navarra", "huella", "NaTicket",
                                                  "Cadena íntegra"))[1], A, shot="full")
        u.step("Ver los plazos de Navarra", "F69 de IVA del 1 al 20.",
               lambda: (env.go(A, f"/foral/plazos?anio={YEAR}"), see(A, "F69"))[1], A)
        ana("Volver a territorio común (Madrid)", "Territorio común.", "configurar_territorio",
            {"territorio": "comun", "comunidad_autonoma": "MD"},
            verify=lambda r: (need(r["territorio"] == "comun", "Sigue foral"), "Territorio común")[1])
        u.step("Comprobar que la página foral indica territorio común", "Aviso de territorio común (AEAT y Verifactu).",
               lambda: (env.go(A, "/foral/"), see(A, "territorio común"))[1], A)
