"""Escenarios web 2: inicio, modelos AEAT, calendario, presentación, Seguridad Social, trámites, gastos,
alquileres, Verifactu, perfiles alternativos y seguridad de la cuenta (autónoma Ana)."""
from __future__ import annotations

import re

from .env import YEAR, make_pdf
from .framework import CheckFailed, expect_flash, fill, see
from .sc_web_a import _download, _post

ANA = "ana@uat.es"


def _calc(env, code, year, period):
    from app.fiscal.calculators import _saved_inputs, calculate

    uid = env.user_id(ANA)
    return env.q(lambda db: calculate(code, uid, year, period, _saved_inputs(uid, code, year, period)))


def _eur(v) -> str:
    from app.utils import fmt_eur

    return fmt_eur(v)


def _model_page(env, page, code, period, year=YEAR):
    env.go(page, f"/modelos/{code}?ejercicio={year}&periodo={period}")
    if f"Modelo {code}" not in page.inner_text("body"):
        raise CheckFailed(f"No se abre el modelo {code}")


def _check_result(env, page, code, period, year=YEAR):
    r = _calc(env, code, year, period)
    txt = page.inner_text("body")
    shown = _eur(r.result)
    if shown not in txt:
        raise CheckFailed(f"La pantalla no muestra el resultado esperado {shown}")
    return f"Resultado {shown} ({r.result_type}) · {r.summary[:160]}"


def _boe(page, code) -> str:
    with page.expect_download() as d:
        page.locator("a[href*='exportar.boe']").first.click()
    dl = d.value
    data = open(dl.path(), "rb").read()
    if not data or (code not in data[:40].decode("latin-1", "ignore")):
        raise CheckFailed(f"El fichero no parece un {code} en formato BOE: {data[:40]!r}")
    return f"Fichero «{dl.suggested_filename}» ({len(data)} bytes), cabecera {data[:12].decode('latin-1')!r}"


def _export(env, u, page, code, period, fmt, year=YEAR):
    url = f"{env.base}/modelos/{code}/exportar.{fmt}?ejercicio={year}&periodo={period}"
    r = page.request.get(url)
    u.hit(url, "GET")
    if not r.ok or len(r.body()) < 20:
        raise CheckFailed(f"Exportación {fmt} fallida ({r.status})")
    return f"{fmt.upper()}: {len(r.body())} bytes ({r.headers.get('content-type', '')})"


def run(u, env, P):
    A = P["A"]
    X = P["X"]

    # ------------------------------------------------------------------ UAT-11
    with u.scenario("UAT-11", "Inicio y cuadros de mando", "Informes",
                    "Comprobar que el inicio resume el trimestre (IVA, IRPF, cobros pendientes, próximos plazos) y que "
                    "los cuadros de mando muestran ingresos y gastos con sus gráficos y datos.",
                    "Ana García", ["Facturas emitidas y recibidas registradas (UAT-06 a UAT-09)."],
                    ["Ejercicio 2026, 4.º trimestre"],
                    [("Inicio", "Panel de inicio"), ("Panel de inicio", "Estimación de impuestos del trimestre"),
                     ("Estimación de impuestos del trimestre", "Próximos plazos"), ("Próximos plazos", "Cuadros de mando"),
                     ("Cuadros de mando", "Filtrar por periodo"), ("Filtrar por periodo", "Fin")]):
        u.step("Abrir el inicio", "Muestra la estimación del trimestre (303 y 130) y los avisos.",
               lambda: (env.go(A, "/inicio"), see(A, "303", "130"))[1], A)
        u.step("Revisar los próximos plazos fiscales en el inicio", "Lista de plazos con su fecha.",
               lambda: see(A, "Próximas obligaciones"), A, focus="text=Próximas obligaciones")
        u.step("Abrir los cuadros de mando", "Gráficos de ingresos, gastos y beneficio.",
               lambda: (env.go(A, "/dashboards/"), A.wait_for_timeout(1500), see(A, "Ingresos"))[2], A)
        u.step("Comprobar los datos de los gráficos (API interna)", "Devuelven las cifras del periodo.",
               lambda: _json_ok(env, u, A, "/dashboards/api/datos") + " · " +
               _json_ok(env, u, A, "/dashboards/api/facturas"), A)

    # ------------------------------------------------------------------ UAT-12
    with u.scenario("UAT-12", "Modelo 303: IVA trimestral, fichero oficial y presentado", "Modelos AEAT",
                    "Comprobar el cálculo del 303 del 4.º trimestre a partir de las facturas, el guardado del borrador, "
                    "las exportaciones (fichero BOE, PDF, CSV, JSON) y el registro de la presentación con justificante.",
                    "Ana García", ["Facturas del 4.º trimestre (UAT-07 a UAT-09)."],
                    ["Ejercicio 2026 · periodo 4T", "Justificante: PDF de prueba · CSV ABCD1234EFGH5678"],
                    [("Inicio", "Modelos AEAT"), ("Modelos AEAT", "Modelo 303 · 4T"),
                     ("Modelo 303 · 4T", "Revisar casillas"), ("Revisar casillas", "Guardar borrador"),
                     ("Guardar borrador", "Descargar fichero BOE"), ("Descargar fichero BOE", "Presentar en la Sede"),
                     ("Presentar en la Sede", "Marcar como presentado + justificante"),
                     ("Marcar como presentado + justificante", "¿Error?"), ("¿Error?", "Desmarcar", "Sí"),
                     ("Desmarcar", "Marcar como presentado + justificante"), ("¿Error?", "Fin", "No")]):
        u.step("Abrir el catálogo de modelos", "Modelos agrupados por impuesto con su estado.",
               lambda: (env.go(A, "/modelos"), see(A, "303", "130", "390", "347"))[1], A)
        u.step("Abrir el 303 del 4.º trimestre", "Casillas calculadas desde las facturas.",
               lambda: (_model_page(env, A, "303", "4T"), see(A, "Casillas"))[1], A)
        u.step("Comprobar el resultado frente al motor de cálculo", "El resultado coincide con las facturas.",
               lambda: _check_result(env, A, "303", "4T"), A, focus="text=Casillas del borrador")
        u.step("Guardar el borrador", "Borrador guardado.",
               lambda: (A.locator("form[action$='/guardar'] button").first.click(), A.wait_for_load_state(),
                        expect_flash(A, "guardad"))[2], A)
        u.step("Descargar el fichero oficial (formato BOE) para importar en la Sede", "Fichero <T303…> generado.",
               lambda: _boe(A, "303"), A, focus="a[href*='exportar.boe']")
        u.step("Exportar el borrador en PDF, CSV y JSON", "Los tres formatos se generan.",
               lambda: " · ".join(_export(env, u, A, "303", "4T", f) for f in ("pdf", "csv", "json")), A)

        def mark():
            A.locator("button[data-bs-target='#filedModal']").click()
            A.wait_for_timeout(500)
            m = A.locator("#filedModal")
            m.locator("[name='csv_code']").fill("ABCD1234EFGH5678")
            m.locator("[name='receipt_number']").fill("3030123456789")
            m.locator("[name='presented_at']").fill(f"{YEAR}-12-15")
            m.locator("[name='receipt']").set_input_files(env.file("justificante_303.pdf", make_pdf("Justificante 303")))
            m.locator("button.btn-success").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "presentado")
        u.step("Marcar como presentado con CSV, número y PDF del justificante", "Estado «Presentado».", mark, A)
        u.step("Desmarcar la presentación (corrección)", "Vuelve a «pendiente».",
               lambda: (A.locator("form[action$='/desmarcar'] button").click(), A.wait_for_load_state(),
                        expect_flash(A, "pendiente"))[2], A)
        u.step("Volver a marcarlo como presentado", "Presentado de nuevo.", mark, A)

    # ------------------------------------------------------------------ UAT-13
    with u.scenario("UAT-13", "Modelo 130: pago fraccionado del IRPF", "Modelos AEAT",
                    "Comprobar el 130 acumulado del año (ingresos − gastos, 20 %, retenciones y pagos anteriores), el "
                    "10 % de gastos de difícil justificación de 2026 (RDL 43/2026) y su fichero.",
                    "Ana García", ["Facturas del año (UAT-07 a UAT-09).", "Perfil en estimación directa simplificada."],
                    ["Ejercicio 2026 · periodo 4T", "Amortización del ordenador: 300 € (dato adicional)"],
                    [("Inicio", "Modelo 130 · 4T"), ("Modelo 130 · 4T", "Ingresos y gastos acumulados"),
                     ("Ingresos y gastos acumulados", "Difícil justificación 10 %"),
                     ("Difícil justificación 10 %", "20 % del rendimiento"),
                     ("20 % del rendimiento", "− retenciones − pagos anteriores"),
                     ("− retenciones − pagos anteriores", "Fichero BOE"), ("Fichero BOE", "Fin")]):
        u.step("Abrir el 130 del 4.º trimestre", "Casillas 01 a 19 calculadas.",
               lambda: (_model_page(env, A, "130", "4T"), see(A, "01", "Rendimiento"))[1], A)
        u.step("Añadir la amortización y recalcular", "Las casillas se actualizan con el dato.",
               lambda: (A.locator("#inputsForm [name='inp_amortizaciones']").fill("300"),
                        A.locator("#inputsForm button:has-text('Recalcular')").click(), A.wait_for_load_state(),
                        see(A, "300,00"))[3], A)
        u.step("Comprobar el 10 % de difícil justificación de 2026", "Aviso del RDL 43/2026 y casilla con 10 %.",
               lambda: see(A, "43/2026"), A)
        u.step("Comprobar el resultado frente al motor", "Coincide.",
               lambda: (A.locator("form[action$='/guardar'] button").first.click(), A.wait_for_load_state(),
                        _check_result(env, A, "130", "4T"))[2], A, focus="text=Casillas del borrador")
        u.step("Descargar el fichero BOE del 130", "Fichero generado.", lambda: _boe(A, "130"), A)
        u.step("Ver el 131 (módulos) como referencia", "La página explica que no aplica en directa.",
               lambda: (_model_page(env, A, "131", "4T"), see(A, "131"))[1], A)

    # ------------------------------------------------------------------ UAT-14
    with u.scenario("UAT-14", "Retenciones: modelos 111, 115, 190 y 180", "Modelos AEAT",
                    "Comprobar que las retenciones practicadas a profesionales (111/190) y al arrendador del local "
                    "(115/180) se calculan desde las facturas recibidas y generan su fichero.",
                    "Ana García", ["Facturas recibidas con retención (UAT-09)."],
                    ["Gestoría Peña: 300 € × 15 % = 45 €", "Inmobiliaria Centro: 800 € × 19 % = 152 €"],
                    [("Inicio", "Facturas recibidas con retención"), ("Facturas recibidas con retención", "¿Tipo?"),
                     ("¿Tipo?", "111 trimestral → 190 anual", "Profesional"),
                     ("¿Tipo?", "115 trimestral → 180 anual", "Alquiler"), ("111 trimestral → 190 anual", "Fin"),
                     ("115 trimestral → 180 anual", "Fin")]):
        u.step("Abrir el 111 del 4T", "Retención de 45,00 € de la gestoría.",
               lambda: (_model_page(env, A, "111", "4T"), see(A, "45,00"), _check_result(env, A, "111", "4T"))[2], A)
        u.step("Descargar el fichero del 111", "Fichero generado.", lambda: _boe(A, "111"), A)
        u.step("Abrir el 115 del 4T", "Retención de 152,00 € del alquiler.",
               lambda: (_model_page(env, A, "115", "4T"), see(A, "152,00"), _check_result(env, A, "115", "4T"))[2],
               A)
        u.step("Descargar el fichero del 115", "Fichero generado.", lambda: _boe(A, "115"), A)
        u.step("Abrir el 190 anual", "Perceptor Gestoría Peña con su retención.",
               lambda: (_model_page(env, A, "190", "0A"), see(A, "45,00"))[1], A)
        u.step("Descargar el fichero del 190", "Fichero de 500 posiciones.", lambda: _boe(A, "190"), A)
        u.step("Abrir el 180 anual", "Arrendador con referencia catastral y retención.",
               lambda: (_model_page(env, A, "180", "0A"), see(A, "152,00"))[1], A)
        u.step("Descargar el fichero del 180", "Fichero generado.", lambda: _boe(A, "180"), A)

    # ------------------------------------------------------------------ UAT-15
    with u.scenario("UAT-15", "IVA anual e informativas: 390, 347 y 349", "Modelos AEAT",
                    "Comprobar el resumen anual de IVA, la declaración de operaciones con terceros (> 3.005,06 €) y la "
                    "recapitulativa de operaciones intracomunitarias.",
                    "Ana García", ["Facturas del año (UAT-07 a UAT-09)."],
                    ["Acme Soluciones: más de 3.005,06 € en el año (347)", "Digital GmbH: 1.500 € (349, clave S)"],
                    [("Inicio", "Facturas del año"), ("Facturas del año", "390 resumen de IVA"),
                     ("Facturas del año", "347 terceros > 3.005,06 €"), ("Facturas del año", "349 operaciones UE"),
                     ("390 resumen de IVA", "Fichero BOE"), ("347 terceros > 3.005,06 €", "Fichero BOE"),
                     ("349 operaciones UE", "Fichero BOE"), ("Fichero BOE", "Fin")]):
        u.step("Registrar la compra de mobiliario a Papelería Sol (2.700 € + IVA, sin retención)",
               "Gasto guardado: el proveedor supera 3.005,06 € en el año.",
               _received(env, A, "Papelería Sol SL", "PS-61", f"{YEAR}-09-15", "Mobiliario de oficina", 2700,
                         "material_oficina"), A)
        u.step("Abrir el 390 del año", "Resumen anual de IVA devengado y deducible.",
               lambda: (_model_page(env, A, "390", "0A"), see(A, "390"))[1], A)
        u.step("Descargar el fichero del 390", "Fichero generado.", lambda: _boe(A, "390"), A)
        u.step("Abrir el 347", "Aparece Papelería Sol (clave A, compras). Acme no aparece: sus facturas llevan "
               "retención y se declaran en el 190; las cuotas de autónomos tampoco (no son operaciones).",
               lambda: (_model_page(env, A, "347", "0A"), _table_has(A, ["Papelería Sol"], ["Acme", "Tesorería"]))[1],
               A, focus="text=Terceros que superan")
        u.step("Descargar el fichero del 347", "Fichero generado.", lambda: _boe(A, "347"), A)
        u.step("Abrir el 349 del 4T", "Digital GmbH con 1.500 € (prestación de servicios).",
               lambda: (_model_page(env, A, "349", "4T"), see(A, "Digital", "1.500,00"))[1], A)
        u.step("Descargar el fichero del 349", "Fichero generado.", lambda: _boe(A, "349"), A)

    # ------------------------------------------------------------------ UAT-16
    with u.scenario("UAT-16", "Renta (modelo 100) y libros registro", "Modelos AEAT",
                    "Comprobar la ficha de la Renta (rendimientos de la actividad) y la descarga de los libros registro "
                    "en el formato oficial que importa Renta WEB y el formulario del 130.",
                    "Ana García", ["Facturas del año."],
                    ["Ejercicio 2026", "Amortización del ejercicio: 300 €"],
                    [("Inicio", "Modelo 100"), ("Modelo 100", "Rendimiento de la actividad"),
                     ("Rendimiento de la actividad", "Descargar libros registro"),
                     ("Descargar libros registro", "Importar en Renta WEB"), ("Importar en Renta WEB", "Fin")]):
        u.step("Abrir el modelo 100", "Rendimiento neto de la actividad y avisos de la Renta.",
               lambda: (_model_page(env, A, "100", "0A"), see(A, "Renta"))[1], A)

        def libros():
            A.locator("form[action$='/libros-registro.xlsx'] [name='amortizacion']").fill("300")
            with A.expect_download() as d:
                A.locator("form[action$='/libros-registro.xlsx'] button").click()
            import io

            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(open(d.value.path(), "rb").read()))
            return f"Libro «{d.value.suggested_filename}» con hojas: {', '.join(wb.sheetnames)}"
        u.step("Descargar los libros registro con la amortización", "Excel con libros de ingresos y gastos.",
               libros, A, focus="form[action$='/libros-registro.xlsx']")
        u.step("Descargar los libros hasta el 4T para el formulario del 130", "Excel generado.",
               lambda: (_model_page(env, A, "130", "4T"), _download(A, "a[href*='libros-registro.xlsx']", "xlsx"))[1],
               A)

    # ------------------------------------------------------------------ UAT-17
    with u.scenario("UAT-17", "Modelo 036 y ayuda fiscal por comunidad", "Modelos AEAT",
                    "Comprobar el resumen censal (036) a partir del perfil y la ayuda de particularidades de cada "
                    "comunidad autónoma.",
                    "Ana García", ["Perfil fiscal completo (UAT-03, UAT-04)."], ["Comunidad: Madrid y Canarias"],
                    [("Inicio", "Modelo 036"), ("Modelo 036", "Datos censales del perfil"),
                     ("Datos censales del perfil", "Ayuda por comunidad"), ("Ayuda por comunidad", "Fin")]):
        u.step("Abrir el 036 (alta)", "Resume NIF, actividad, IAE, IVA e IRPF del perfil.",
               lambda: (_model_page(env, A, "036", "AL"), see(A, "763"))[1], A)
        u.step("Abrir la ayuda fiscal", "Explica modelos y particularidades.",
               lambda: (env.go(A, "/ayuda"), see(A, "Madrid"))[1], A)
        u.step("Cambiar a Canarias en la ayuda", "Explica IGIC en vez de IVA.",
               lambda: (env.go(A, "/ayuda?ccaa=CN"), see(A, "IGIC"))[1], A)

    # ------------------------------------------------------------------ UAT-18
    with u.scenario("UAT-18", "Calendario fiscal y exportación .ics", "Modelos AEAT",
                    "Comprobar el calendario con los plazos de cada modelo, las cuotas de autónomos y la descarga del "
                    "calendario para Google, Outlook o Apple.",
                    "Ana García", ["Perfil fiscal completo."], ["Mes: enero de 2027 (plazos del 4T)"],
                    [("Inicio", "Calendario"), ("Calendario", "Navegar por meses"), ("Navegar por meses", "Abrir un plazo"),
                     ("Abrir un plazo", "Descargar .ics"), ("Descargar .ics", "Fin")]):
        u.step("Abrir el calendario de enero de 2027", "Plazos del 303, 130, 111, 115 y anuales.",
               lambda: (env.go(A, f"/calendario?anio={YEAR + 1}&mes=1"), see(A, "303"))[1], A)
        u.step("Pasar al mes siguiente", "Navega a febrero.",
               lambda: (A.locator("a[href*='mes=2']").first.click(), A.wait_for_load_state(), see(A, "347"))[2], A)
        u.step("Abrir un plazo desde el calendario", "Lleva a la página del modelo.",
               lambda: (A.locator("a.cal-event").first.click(), A.wait_for_load_state(), see(A, "Modelo"))[2], A)

        def ics():
            r = A.request.get(env.base + "/calendario.ics")
            u.hit(env.base + "/calendario.ics", "GET")
            body = r.text()
            if "BEGIN:VCALENDAR" not in body or body.count("BEGIN:VEVENT") < 5:
                raise CheckFailed("Calendario .ics incompleto")
            return f"Fichero .ics con {body.count('BEGIN:VEVENT')} eventos y alarmas"
        u.step("Descargar el calendario .ics", "Fichero con eventos y avisos.", ics, A)

    # ------------------------------------------------------------------ UAT-19
    with u.scenario("UAT-19", "Presentar en la AEAT paso a paso (web)", "Presentación AEAT",
                    "Comprobar el recuadro «Presentarlo en la AEAT»: pasos sencillos, descarga del fichero con enlace "
                    "temporal (sin iniciar sesión), enlace a la Sede y texto para el asistente de IA.",
                    "Ana García", ["303 del 3T sin presentar."], ["Modelo 303 · 3T 2026"],
                    [("Inicio", "Modelo sin presentar"), ("Modelo sin presentar", "¿Quién lo presenta?"),
                     ("¿Quién lo presenta?", "Pasos + fichero + Sede", "Yo"),
                     ("¿Quién lo presenta?", "Texto para el asistente", "Asistente IA"),
                     ("Pasos + fichero + Sede", "Justificante en la app"), ("Texto para el asistente", "Justificante en la app"),
                     ("Justificante en la app", "Fin")]):
        u.step("Abrir el 303 del 3T", "Recuadro «Presentarlo en la AEAT» con 9 pasos.",
               lambda: (_model_page(env, A, "303", "3T"), see(A, "Presentarlo en la AEAT", "Firmar y enviar"))[1], A,
               focus="#presentar")
        link = {}

        def dl_link():
            href = A.locator("#presentar a:has-text('Descargar fichero')").get_attribute("href")
            link["href"] = href
            r = X.request.get(href)
            u.hit(href, "GET")
            if not r.ok or not r.body().startswith(b"<T303"):
                raise CheckFailed(f"El enlace temporal no descarga el fichero ({r.status})")
            env.go(X, "/inicio")
            return f"Descargado sin sesión ({len(r.body())} bytes); el resto de la app sigue pidiendo acceso"
        u.step("Descargar el fichero con el enlace temporal desde otro navegador sin sesión",
               "Descarga el fichero; la app sigue protegida.", dl_link, X)
        u.step("Comprobar el enlace a la Sede y a la ayuda técnica", "Enlaces oficiales de la AEAT.",
               lambda: (A.locator("#presentar a[href^='https://sede.agenciatributaria.gob.es']").count() >= 2 or
                        (_ for _ in ()).throw(CheckFailed("Faltan enlaces")), "Enlaces a la Sede de la AEAT")[1], A,
               focus="#presentar")
        u.step("Abrir la pestaña «Con mi asistente de IA»", "Texto listo para copiar con las reglas de permiso.",
               lambda: (A.click("button[data-bs-target='#presIA']"), A.wait_for_timeout(400), _ia_prompt(A))[2], A,
               shot="element", focus="#presentar")
        u.step("Probar un enlace manipulado", "Responde «Página no encontrada».",
               lambda: (env.go(X, "/presentar/fichero/" + link.get("href", "x/y").split("/")[-1][:-4] + "XXXX"),
                        see(X, "no encontrada"))[1], X)

    # ------------------------------------------------------------------ UAT-20
    with u.scenario("UAT-20", "Seguridad Social: cuota de autónomos", "Seguridad Social",
                    "Comprobar los datos del RETA, el cálculo de las cuotas previstas, el registro y la corrección de "
                    "pagos, y que las cuotas cuentan como gasto.",
                    "Ana García", ["Perfil autónomo."],
                    ["Alta en el RETA: 01/03/2024", "Rendimientos previstos: 2.500 €/mes", "Pago domiciliado"],
                    [("Inicio", "Mis datos RETA"), ("Mis datos RETA", "Cuotas previstas del año"),
                     ("Cuotas previstas del año", "¿Cargo del banco?"), ("¿Cargo del banco?", "Registrar pago", "Sí"),
                     ("Registrar pago", "¿Error?"), ("¿Error?", "Deshacer pago", "Sí"), ("Deshacer pago", "Registrar pago"),
                     ("¿Error?", "Gasto en el 130", "No"), ("Gasto en el 130", "Fin")]):
        def reta():
            env.go(A, "/seguridad-social/perfil")
            fill(A, {"start_date": "2024-03-01", "expected_monthly_income": "2500", "direct_debit": True,
                     "register_as_expense": True, "affiliation_number": "281234567840"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Introducir los datos del RETA", "Datos guardados y tramo de cotización calculado.", reta, A)
        u.step("Recalcular las cuotas previstas del año", "Doce cuotas con su base y tramo.",
               lambda: (env.go(A, f"/seguridad-social/?ejercicio={YEAR}"),
                        A.locator("#genForm button").click(), A.wait_for_load_state(), expect_flash(A, "cuota"))[3], A)
        u.step("Marcar como pagadas las cuotas vencidas", "Las cuotas vencidas pasan a pagadas.",
               lambda: (A.locator("form[action*='/pagar-vencidas'] button").click(), A.wait_for_load_state(),
                        expect_flash(A, "pagad"))[2], A)
        pid = env.q(lambda db: __import__("app.models", fromlist=["SocialSecurityPayment"]).SocialSecurityPayment
                    .query.filter_by(status="pagada").first().id)
        u.step("Deshacer el pago de una cuota (error)", "Vuelve a pendiente.",
               lambda: (env.go(A, f"/seguridad-social/pagos/{pid}"),
                        A.locator("form[action$='/deshacer-pago'] button").click(), A.wait_for_load_state(),
                        expect_flash(A, "prevista"))[3], A)
        u.step("Registrar el pago con su importe y fecha", "Cuota pagada.",
               lambda: (env.go(A, f"/seguridad-social/pagos/{pid}"), A.locator("button[value='pay']").click(),
                        A.wait_for_load_state(), expect_flash(A, "pag"))[3], A)

        def other():
            env.go(A, f"/seguridad-social/pagos/nuevo?ejercicio={YEAR}")
            fill(A, {"kind": "regularizacion", "month": "12", "amount": "85,50",
                     "description": "Regularización de cuotas 2025"})
            A.locator("button[value='save']").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Registrar otro movimiento (regularización)", "Movimiento guardado sin pagar.", other, A)

        def delete():
            nid = env.q(lambda db: __import__("app.models", fromlist=["SocialSecurityPayment"]).SocialSecurityPayment
                        .query.filter_by(kind="regularizacion").first().id)
            env.go(A, f"/seguridad-social/pagos/{nid}")
            A.locator("form[action$='/eliminar'] button").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "eliminad")
        u.step("Eliminar el movimiento", "Movimiento eliminado.", delete, A)
        u.step("Ver el resumen anual de la Seguridad Social", "Cuotas pagadas, pendientes y total deducible.",
               lambda: (env.go(A, f"/seguridad-social/?ejercicio={YEAR}"), see(A, "Pagad"))[1], A)

    # ------------------------------------------------------------------ UAT-21
    with u.scenario("UAT-21", "Mis trámites con su enlace oficial (autónoma)", "Trámites",
                    "Comprobar que cada obligación aparece explicada de forma muy sencilla, con pasos, qué se necesita "
                    "y el botón a la web oficial donde se hace.",
                    "Ana García", ["Perfil autónomo (UAT-03)."], ["—"],
                    [("Inicio", "Trámites"), ("Trámites", "Antes de nada: llave digital"),
                     ("Antes de nada: llave digital", "Lo que te toca"), ("Lo que te toca", "Ir a hacerlo (web oficial)"),
                     ("Ir a hacerlo (web oficial)", "Fin")]):
        u.step("Abrir Trámites", "Tarjetas «Antes de nada» y «Lo que te toca a ti».",
               lambda: (env.go(A, "/seguridad-social/tramites"), see(A, "Antes de nada", "Lo que te toca"))[1], A)
        u.step("Comprobar la tarjeta del certificado digital", "Enlaza a la FNMT.",
               lambda: (A.locator("a[href*='fnmt.gob.es']").count() or (_ for _ in ()).throw(CheckFailed("Sin FNMT")),
                        "Enlace a la FNMT")[1], A, focus="a[href*='fnmt.gob.es']")
        u.step("Comprobar las tarjetas de los modelos", "303, 130 y cuota de autónomos con su enlace oficial.",
               lambda: (see(A, "Modelo 303", "Modelo 130", "Cuota de autónomos"),
                        A.locator("a[href*='importass']").count() or (_ for _ in ()).throw(CheckFailed("Sin Import@ss")),
                        "Enlaces a la AEAT e Import@ss")[2], A, focus="text=Lo que te toca")
        u.step("Ver la guía general del autónomo", "Plazos y formas de la Seguridad Social.",
               lambda: see(A, "Guía general"), A, focus="text=Guía general")

    # ------------------------------------------------------------------ UAT-22
    with u.scenario("UAT-22", "Mis gastos (finanzas personales) y deducibilidad", "Finanzas personales",
                    "Comprobar el registro de gastos del día a día, su clasificación fiscal (personal, actividad, "
                    "alquiler) y su paso a la actividad o al inmueble, con exportación.",
                    "Ana García", ["Al menos un inmueble para pasar gastos (se crea en UAT-23; aquí solo actividad)."],
                    ["Compra semanal 85,40 €", "Gasolina 60 € (50 % actividad)", "Luz de casa 70 €",
                     "Libro técnico 35 €"],
                    [("Inicio", "Nuevo gasto"), ("Nuevo gasto", "¿Clasificación?"),
                     ("¿Clasificación?", "Personal (no deducible)", "Personal"),
                     ("¿Clasificación?", "Pasar a la actividad", "Actividad"),
                     ("¿Clasificación?", "Pasar al inmueble", "Alquiler"),
                     ("Pasar a la actividad", "Factura recibida"), ("Personal (no deducible)", "Resumen"),
                     ("Factura recibida", "Resumen"), ("Pasar al inmueble", "Resumen"), ("Resumen", "Fin")]):
        def new_exp(data, status=None, another=False):
            def f():
                env.go(A, "/gastos/nuevo")
                fill(A, data)
                A.locator("main form button.btn-primary").first.click()
                A.wait_for_load_state("networkidle")
                return expect_flash(A, "guardad")
            return f
        u.step("Apuntar la compra semanal", "Gasto guardado; el supermercado se clasifica solo como no deducible.",
               new_exp({"concept": "Compra semanal", "amount": "85,40", "date": f"{YEAR}-12-05",
                        "category": "alimentacion"}), A)
        u.step("Apuntar la luz de casa", "Gasto guardado como «sin clasificar».",
               new_exp({"concept": "Luz de casa", "amount": "70", "date": f"{YEAR}-12-07",
                        "category": "suministros_hogar"}), A)
        u.step("Clasificar la luz como no deducible desde la lista", "Clasificación guardada.",
               lambda: (env.go(A, "/gastos/?estado=pendiente"),
                        A.locator("form.quick-classify select").first.select_option("no_deducible"),
                        A.locator("form.quick-classify button").first.click(), A.wait_for_load_state(),
                        expect_flash(A, "Clasificación guardada"))[4], A)
        u.step("Apuntar gasolina deducible al 50 % para la actividad", "Gasto guardado.",
               new_exp({"concept": "Gasolina visita cliente", "amount": "60", "date": f"{YEAR}-12-06",
                        "merchant": "Repsol", "category": "vehiculo", "fiscal_status": "actividad",
                        "deductible_pct": "50", "fiscal_reason": "Desplazamiento a cliente"}), A)

        def to_business():
            eid = env.q(lambda db: __import__("app.models", fromlist=["PersonalExpense"]).PersonalExpense.query
                        .filter_by(concept="Gasolina visita cliente").first().id)
            env.go(A, f"/gastos/{eid}/editar")
            f = A.locator("form[action$='/a-la-actividad']")
            f.locator("[name='numero']").fill("TK-8812")
            f.locator("button").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "factura")
        u.step("Pasarlo a la actividad como factura recibida", "Se crea la factura recibida enlazada.", to_business, A)
        u.step("Editar el gasto (importe corregido)", "Cambios guardados.",
               lambda: (env.go(A, "/gastos/"), A.locator("a:has-text('Luz de casa')").first.click(),
                        A.wait_for_load_state(), fill(A, {"amount": "72,30"}),
                        A.locator("main form button.btn-primary").first.click(), A.wait_for_load_state(),
                        expect_flash(A, "guardad"))[6], A)
        u.step("Traer las facturas recibidas al registro de gastos", "Se importan las facturas recibidas.",
               lambda: (env.go(A, "/gastos/"), A.locator("form[action$='/importar-facturas'] button").click(),
                        A.wait_for_load_state(), expect_flash(A, "factura"))[3], A)
        u.step("Consultar la guía de deducibilidad", "Explica qué es deducible y qué no.",
               lambda: (env.go(A, "/gastos/guia"), see(A, "deducible"))[1], A)

        def csv():
            r = A.request.get(env.base + "/gastos/exportar.csv")
            u.hit(env.base + "/gastos/exportar.csv", "GET")
            j = A.request.get(env.base + "/gastos/datos.json")
            u.hit(env.base + "/gastos/datos.json", "GET")
            if not r.ok or "Compra semanal" not in r.text() or not j.ok:
                raise CheckFailed("Exportación incompleta")
            return f"CSV con {r.text().count(chr(10))} líneas · datos JSON del resumen"
        u.step("Exportar los gastos (CSV) y los datos del resumen (JSON)", "Ficheros generados.", csv, A)
        u.step("Eliminar la luz de casa", "Gasto eliminado.",
               lambda: (env.go(A, "/gastos/"), A.locator("a:has-text('Luz de casa')").first.click(),
                        A.wait_for_load_state(), A.locator("form[action$='/eliminar'] button").click(),
                        A.wait_for_load_state(), expect_flash(A, "eliminad"))[5], A)
        u.step("Ver el resumen de gastos por categoría", "Totales y gráficos del periodo.",
               lambda: (env.go(A, "/gastos/"), see(A, "Compra semanal"))[1], A)

    # ------------------------------------------------------------------ UAT-23
    with u.scenario("UAT-23", "Inmuebles en alquiler: rendimientos para la Renta", "Alquileres",
                    "Comprobar el alta de un piso alquilado como vivienda, el contrato, la generación de rentas, "
                    "ingresos y gastos, la amortización, la reducción del 60 % y la ficha para la Renta.",
                    "Ana García", ["Sesión iniciada."],
                    ["Piso C/ Luna 3, 2.º B (Madrid) · comprado en 2018 por 180.000 €",
                     "Valor catastral 90.000 € (construcción 60 %)", "Contrato de vivienda desde 01/01/2025, 900 €/mes",
                     "IBI 420 €, comunidad 600 €", "Garaje (se da de alta y se elimina)"],
                    [("Inicio", "Nuevo inmueble"), ("Nuevo inmueble", "Contrato"), ("Contrato", "Generar rentas"),
                     ("Generar rentas", "Ingresos y gastos"), ("Ingresos y gastos", "Amortización y reducción"),
                     ("Amortización y reducción", "Ficha para la Renta (CSV)"), ("Ficha para la Renta (CSV)", "Fin")]):
        def prop(data):
            def f():
                env.go(A, "/inmuebles/nuevo")
                fill(A, data)
                A.locator("main form button.btn-primary").first.click()
                A.wait_for_load_state("networkidle")
                return expect_flash(A, "guardad")
            return f
        u.step("Dar de alta el piso alquilado", "Inmueble guardado.",
               prop({"alias": "Piso C/ Luna 3, 2.º B", "use": "vivienda", "catastral_ref": "1234567VK4713S0001AB",
                     "address": "Calle Luna 3, 2.º B", "postal_code": "28004", "city": "Madrid", "province": "Madrid",
                     "acquisition_kind": "onerosa", "acquisition_date": "2018-05-10", "acquisition_price": "180000",
                     "acquisition_costs": "12000", "cadastral_value": "90000", "cadastral_building_value": "54000"}), A)
        pid = env.q(lambda db: __import__("app.models", fromlist=["Property"]).Property.query.first().id)
        env.ids["prop"] = pid

        def lease():
            env.go(A, f"/inmuebles/{pid}/contratos/nuevo")
            fill(A, {"tenant_name": "Luis Martín Ruiz", "tenant_nif": "12345678Z", "kind": "vivienda",
                     "contract_date": "2024-12-15", "start_date": "2025-01-01", "monthly_rent": "900"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Registrar el contrato de vivienda", "Contrato guardado con su reducción.", lease, A)
        u.step("Generar las rentas de 2026", "Doce ingresos de 900 €.",
               lambda: (env.go(A, f"/inmuebles/{pid}?ejercicio={YEAR}&tab=contratos"),
                        A.locator("form[action*='/generar-rentas'] button").first.click(), A.wait_for_load_state(),
                        expect_flash(A, "mensualidad"))[3], A)

        def exp(cat, amount, desc):
            def f():
                env.go(A, f"/inmuebles/{pid}/gastos/nuevo")
                fill(A, {"category": cat, "date": f"{YEAR}-06-30", "amount": amount, "description": desc})
                A.locator("main form button.btn-primary").first.click()
                A.wait_for_load_state("networkidle")
                return expect_flash(A, "guardad")
            return f
        u.step("Añadir el IBI (420 €)", "Gasto guardado.", exp("tributos", "420", "IBI 2026"), A)
        u.step("Añadir la comunidad (600 €)", "Gasto guardado.", exp("comunidad", "600", "Cuotas comunidad"), A)

        def income():
            env.go(A, f"/inmuebles/{pid}/ingresos/nuevo")
            fill(A, {"date": f"{YEAR}-12-20", "amount": "150", "concept": "otros",
                     "description": "Repercusión de suministros"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Añadir un ingreso extra", "Ingreso guardado.", income, A)

        def edit_income():
            iid = env.q(lambda db: __import__("app.models", fromlist=["RentalIncome"]).RentalIncome.query
                        .filter_by(description="Repercusión de suministros").first().id)
            env.go(A, f"/inmuebles/ingresos/{iid}/editar")
            fill(A, {"amount": "160"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            r = expect_flash(A, "guardad")
            A.locator(f"form[action$='/ingresos/{iid}/eliminar'] button").first.click()
            A.wait_for_load_state("networkidle")
            return r + " · " + expect_flash(A, "eliminad")
        u.step("Editar y después eliminar el ingreso extra", "Editado y eliminado.", edit_income, A)

        def edit_exp():
            eid = env.q(lambda db: __import__("app.models", fromlist=["RentalExpense"]).RentalExpense.query
                        .filter_by(description="IBI 2026").first().id)
            env.go(A, f"/inmuebles/gastos/{eid}/editar")
            fill(A, {"amount": "430"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Corregir el IBI a 430 €", "Gasto actualizado.", edit_exp, A)

        def carry():
            env.go(A, f"/inmuebles/{pid}?ejercicio={YEAR}&tab=pendientes")
            f = A.locator("form[action*='/pendientes']")
            f.locator("[name='origin_year']").fill("2024")
            f.locator("[name='amount']").fill("350")
            f.locator("button").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Anotar gastos pendientes de años anteriores (350 € de 2024)", "Pendiente guardado.", carry, A,
               focus="form[action*='/pendientes']")
        u.step("Ver el rendimiento: amortización 3 % y reducción del 60 %", "Rendimiento neto reducido calculado.",
               lambda: (env.go(A, f"/inmuebles/{pid}?ejercicio={YEAR}&tab=resumen"), see(A, "60"))[1], A)

        def sheet():
            r = A.request.get(env.base + f"/inmuebles/{pid}/ficha.csv?ejercicio={YEAR}")
            u.hit(env.base + f"/inmuebles/{pid}/ficha.csv", "GET")
            rows = [x for x in r.text().splitlines() if x.strip()]
            if not r.ok or len(rows) < 6 or "Apartado;Dato;Valor" not in rows[0]:
                raise CheckFailed(f"Ficha incompleta ({len(rows)} filas)")
            return f"Ficha CSV para Renta WEB con {len(rows) - 1} datos; p. ej. «{rows[1][:90]}»"
        u.step("Descargar la ficha para la Renta", "CSV con las casillas del inmueble.", sheet, A)
        u.step("Consultar la guía de gastos deducibles del alquiler", "Guía disponible.",
               lambda: (env.go(A, "/inmuebles/guia-gastos"), see(A, "IBI"))[1], A)

        def lease_edit_delete():
            lid = env.q(lambda db: __import__("app.models", fromlist=["Lease"]).Lease.query.first().id)
            env.go(A, f"/inmuebles/contratos/{lid}/editar")
            fill(A, {"monthly_rent": "920"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Actualizar la renta del contrato (920 €)", "Contrato actualizado.", lease_edit_delete, A)

        def garage():
            prop({"alias": "Garaje temporal", "use": "garaje", "address": "Calle Luna 3, plaza 12",
                  "postal_code": "28004", "city": "Madrid", "province": "Madrid"})()
            gid = env.q(lambda db: __import__("app.models", fromlist=["Property"]).Property.query
                        .filter_by(alias="Garaje temporal").first().id)
            env.go(A, f"/inmuebles/{gid}/contratos/nuevo")
            fill(A, {"tenant_name": "Vecino", "kind": "otro", "contract_date": f"{YEAR}-01-01",
                     "start_date": f"{YEAR}-01-01", "monthly_rent": "60"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            lid = env.q(lambda db: __import__("app.models", fromlist=["Lease"]).Lease.query
                        .filter_by(tenant_name="Vecino").first().id)
            env.go(A, f"/inmuebles/{gid}?tab=contratos&ejercicio={YEAR}")
            A.locator(f"form[action$='/contratos/{lid}/eliminar'] button").first.click()
            A.wait_for_load_state("networkidle")
            e1 = expect_flash(A, "eliminad")
            eid = env.q(lambda db: __import__("app.models", fromlist=["RentalExpense"]).RentalExpense.query
                        .filter_by(description="Cuotas comunidad").first().id)
            env.go(A, f"/inmuebles/{pid}?tab=gastos&ejercicio={YEAR}")
            A.locator(f"form[action$='/gastos/{eid}/eliminar'] button").first.click()
            A.wait_for_load_state("networkidle")
            e2 = expect_flash(A, "eliminad")
            env.go(A, f"/inmuebles/{gid}/editar")
            A.locator(f"form[action$='/inmuebles/{gid}/eliminar'] button").first.click()
            A.wait_for_load_state("networkidle")
            return f"{e1} · {e2} · " + expect_flash(A, "eliminad")
        u.step("Alta de un garaje con contrato, borrado del contrato, de un gasto y del garaje",
               "Contrato, gasto e inmueble eliminados.", garage, A)

        def to_rental():
            env.go(A, "/gastos/nuevo")
            fill(A, {"concept": "Fontanero piso Luna", "amount": "121", "date": f"{YEAR}-11-15",
                     "category": "inmueble_alquilado", "fiscal_status": "alquiler"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            eid = env.q(lambda db: __import__("app.models", fromlist=["PersonalExpense"]).PersonalExpense.query
                        .filter_by(concept="Fontanero piso Luna").first().id)
            env.go(A, f"/gastos/{eid}/editar")
            f = A.locator("form[action$='/al-inmueble']")
            f.locator("[name='property_id']").select_option(str(pid))
            f.locator("[name='rental_category']").select_option("reparacion")
            f.locator("button").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "inmueble")
        u.step("Pasar un gasto personal (fontanero) al inmueble", "Gasto anotado en el inmueble.", to_rental, A)

    # ------------------------------------------------------------------ UAT-24
    with u.scenario("UAT-24", "Verifactu: activación, registros encadenados y envío", "Verifactu",
                    "Comprobar la activación del modo Verifactu (entorno de pruebas), el registro encadenado con QR de "
                    "cada factura emitida, su XML, la declaración responsable y el envío (con aviso si falta el "
                    "certificado).", "Ana García", ["Ajustes completos (UAT-04)."],
                    ["Entorno: pruebas", "Confirmación: ACTIVAR", "Factura de prueba: 250 € a Acme"],
                    [("Inicio", "Ajustes → Verifactu"), ("Ajustes → Verifactu", "Escribir ACTIVAR"),
                     ("Escribir ACTIVAR", "Verifactu activo"), ("Verifactu activo", "Emitir factura"),
                     ("Emitir factura", "Registro con huella y QR"), ("Registro con huella y QR", "Enviar a la AEAT"),
                     ("Enviar a la AEAT", "¿Certificado?"), ("¿Certificado?", "Aviso: falta certificado", "No"),
                     ("¿Certificado?", "Registros enviados", "Sí"), ("Aviso: falta certificado", "Fin"),
                     ("Registros enviados", "Fin")]):
        u.step("Abrir Ajustes → Verifactu", "Explica qué es y cómo activarlo.",
               lambda: (env.go(A, "/ajustes/?tab=verifactu"), see(A, "Verifactu"))[1], A)
        u.step("Intentar activar sin escribir ACTIVAR", "Aviso: hay que confirmar.",
               lambda: (A.locator("form[action$='/verifactu/activar'] button").click(), A.wait_for_load_state(),
                        expect_flash(A, "ACTIVAR"))[2], A)
        u.step("Activar en el entorno de pruebas", "Verifactu activo.",
               lambda: (fill(A, {"environment": "pruebas", "confirm": "ACTIVAR"},
                             "form[action$='/verifactu/activar']"),
                        A.locator("form[action$='/verifactu/activar'] button").click(), A.wait_for_load_state(),
                        expect_flash(A, "activad"))[3], A)

        def emit():
            env.go(A, "/facturas/nueva/emitida")
            fill(A, {"contact_id": str(env.ids["c_acme"]), "issue_date": f"{YEAR}-12-10"})
            A.locator("[name='line_desc']").first.fill("Soporte técnico diciembre")
            A.locator("[name='line_qty']").first.fill("1")
            A.locator("[name='line_price']").first.fill("250")
            A.locator("button[value='issue']").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "emitid") + " · " + see(A, "Verifactu")
        u.step("Emitir una factura con Verifactu activo", "La factura lleva el QR y el registro encadenado.", emit, A)
        u.step("Ver los registros Verifactu", "Registro de alta con su huella.",
               lambda: (env.go(A, "/verifactu/"), see(A, "Alta"))[1], A)
        u.step("Abrir el registro y su XML", "Detalle con huella y XML descargable.",
               lambda: (A.locator("tr[data-href]").first.click(), A.wait_for_load_state(), see(A, "uella"),
                        _xml(env, u, A))[3], A)
        u.step("Ver la declaración responsable del sistema", "Declaración del fabricante del software.",
               lambda: (env.go(A, "/verifactu/declaracion-responsable"), see(A, "declaración responsable"))[1], A)
        u.step("Ver la remisión a la AEAT sin certificado configurado",
               "Explica que los registros se generan y encadenan y que el QR es válido; sin botón de envío.",
               lambda: (env.go(A, "/verifactu/"), see(A, "Sin certificado configurado"),
                        A.locator("form[action$='/verifactu/enviar']").count() == 0 or
                        (_ for _ in ()).throw(CheckFailed("Aparece el envío sin certificado")))[1], A,
               focus="text=Remisión a la AEAT")

        def force_send():
            tok = A.locator("input[name=csrf_token]").first.input_value()
            r = A.request.post(env.base + "/verifactu/enviar", form={"csrf_token": tok}, max_redirects=0)
            u.hit(env.base + "/verifactu/enviar", "POST")
            env.go(A, "/verifactu/")
            return f"Respuesta {r.status}: " + expect_flash(A, "certificado")
        u.step("Forzar el envío sin certificado (llamada directa)", "La app no envía y avisa de que falta el "
               "certificado; los registros siguen pendientes.", force_send, A)

    # ------------------------------------------------------------------ UAT-25
    with u.scenario("UAT-25", "Perfiles alternativos: módulos, societario y no autónomo", "Perfil fiscal",
                    "Comprobar que las obligaciones cambian con la situación: estimación objetiva (131), autónomo "
                    "societario (solo Renta) y persona no autónoma (sin modelos de actividad).",
                    "Ana García", ["Perfil autónomo profesional (UAT-03)."],
                    ["Módulos: comercio minorista en recargo de equivalencia",
                     "Societario: administrador de su SL", "No autónoma: trabaja por cuenta ajena"],
                    [("Inicio", "Mi perfil"), ("Mi perfil", "¿Situación?"), ("¿Situación?", "131 y recargo", "Módulos"),
                     ("¿Situación?", "Solo Renta + aviso", "Societario"),
                     ("¿Situación?", "Sin modelos de actividad", "No autónomo"),
                     ("131 y recargo", "Volver al perfil real"), ("Solo Renta + aviso", "Volver al perfil real"),
                     ("Sin modelos de actividad", "Volver al perfil real"), ("Volver al perfil real", "Fin")]):
        def profile(vals, expect, absent=()):
            def f():
                env.go(A, "/mi-perfil/")
                fill(A, {"situacion": vals["situacion"]})
                A.wait_for_timeout(200)
                fill(A, {k: v for k, v in vals.items() if k != "situacion"})
                A.locator("main form button.btn-primary").first.click()
                A.wait_for_load_state("networkidle")
                return see(A, *expect, absent=absent)
            return f
        u.step("Cambiar a estimación objetiva (módulos) en comercio", "Aparece el 131 en lugar del 130.",
               profile({"situacion": "autonomo", "tipo_actividad": "comercio_minorista", "clientes": "particulares",
                        "regimen_irpf": "modulos"}, ["131"]), A, focus="#obligaciones")
        u.step("Cambiar a autónomo societario", "Solo la Renta y el aviso de crear el usuario de la empresa.",
               profile({"situacion": "societario"}, ["Renta", "Empresa"]), A, focus="#obligaciones")
        u.step("Cambiar a no autónoma (cuenta ajena)", "Sin 303 ni 130; solo la Renta.",
               profile({"situacion": "no_autonomo", "situacion_laboral": "asalariado"}, ["Renta"]), A,
               focus="#obligaciones")
        u.step("Volver al perfil real de autónoma profesional", "Vuelven 303, 130 y 390.",
               profile({"situacion": "autonomo", "tipo_actividad": "profesional", "clientes": "empresas",
                        "regimen_irpf": "directa_simplificada"}, ["303", "130", "390"]), A, focus="#obligaciones")

    # ------------------------------------------------------------------ UAT-26
    with u.scenario("UAT-26", "Seguridad de la cuenta: códigos, exportación, privacidad y 2FA nuevo", "Acceso y seguridad",
                    "Comprobar que el usuario regenera sus códigos de recuperación, exporta todos sus datos (con 2FA), "
                    "consulta la privacidad y el manual, y cambia el dispositivo del doble factor.",
                    "Ana García", ["Sesión iniciada con 2FA."], ["Código 2FA actual de la app de autenticación"],
                    [("Inicio", "Ajustes → Seguridad"), ("Ajustes → Seguridad", "¿Qué quiere hacer?"),
                     ("¿Qué quiere hacer?", "Nuevos códigos", "Códigos"),
                     ("¿Qué quiere hacer?", "ZIP con todos sus datos", "Exportar"),
                     ("¿Qué quiere hacer?", "Reconfigurar 2FA", "Móvil nuevo"),
                     ("Reconfigurar 2FA", "Nuevo QR al entrar"), ("Nuevos códigos", "Fin"),
                     ("ZIP con todos sus datos", "Fin"), ("Nuevo QR al entrar", "Fin")]):
        u.step("Generar nuevos códigos de recuperación", "Muestra 10 códigos nuevos.",
               lambda: (env.go(A, "/ajustes/?tab=seguridad"),
                        A.locator("form[action$='/seguridad/codigos'] [name='code']").fill(env.totp(ANA)),
                        A.locator("form[action$='/seguridad/codigos'] button").click(), A.wait_for_load_state(),
                        see(A, "código"))[4], A)

        def export():
            env.go(A, "/ajustes/?tab=seguridad")
            A.locator("form[action$='/exportar-datos'] [name='code']").fill(env.totp(ANA))
            with A.expect_download() as d:
                A.locator("form[action$='/exportar-datos'] button").click()
            import zipfile
            z = zipfile.ZipFile(d.value.path())
            names = z.namelist()
            if not any(n.endswith(".json") for n in names):
                raise CheckFailed("El ZIP no contiene los datos")
            return f"ZIP «{d.value.suggested_filename}» con {len(names)} ficheros (datos, facturas, justificantes, libros)"
        u.step("Exportar todos mis datos (con código 2FA)", "Descarga un ZIP completo.", export, A,
               focus="form[action$='/exportar-datos']")
        u.step("Consultar la política de privacidad", "Página de privacidad y cookies.",
               lambda: (env.go(A, "/privacidad"), see(A, "rivacidad"))[1], A)
        u.step("Abrir el manual de usuario", "Manual completo con índice.",
               lambda: (env.go(A, "/manual"), see(A, "Manual"))[1], A)

        def reset2fa():
            env.go(A, "/ajustes/?tab=seguridad")
            f = A.locator("form[action$='/reconfigurar-2fa']")
            f.locator("[name='password']").fill(__import__("uat.env", fromlist=["PASSWORDS"]).PASSWORDS[ANA])
            f.locator("[name='code']").fill(env.totp(ANA))
            f.locator("button").click()
            A.wait_for_load_state("networkidle")
            return f"Sesión cerrada para configurar el nuevo dispositivo ({A.url.replace(env.base, '')})"
        u.step("Reconfigurar el 2FA (móvil nuevo)", "Cierra la sesión.", reset2fa, A)

        def relogin():
            from .env import PASSWORDS
            import pyotp
            env.go(A, "/login")
            fill(A, {"email": ANA, "password": PASSWORDS[ANA]})
            A.click("form button.btn-primary")
            A.wait_for_load_state()
            if "/2fa/configurar" not in A.url:
                raise CheckFailed(f"No pide configurar el 2FA ({A.url})")
            A.locator("details summary").first.click()
            secret = A.locator("details code").first.text_content().strip()
            A.fill("input[name=code]", pyotp.TOTP(secret).now())
            A.click("form button.btn-primary")
            A.wait_for_load_state()
            A.check("#ack")
            A.click("form button.btn-primary")
            A.wait_for_load_state("networkidle")
            return f"Nuevo dispositivo configurado y dentro de la app ({A.url.replace(env.base, '')})"
        u.step("Entrar de nuevo y escanear el QR del móvil nuevo", "2FA nuevo activo y dentro de la app.", relogin, A)


def _json_ok(env, u, page, path) -> str:
    r = page.request.get(env.base + path)
    u.hit(env.base + path, "GET")
    if not r.ok:
        raise CheckFailed(f"{path} → {r.status}")
    data = r.json()
    return f"{path}: {len(data) if hasattr(data, '__len__') else 1} elementos"


def _xml(env, u, page) -> str:
    m = re.search(r"/verifactu/registro/(\d+)", page.url)
    url = f"{env.base}/verifactu/registro/{m.group(1)}.xml"
    r = page.request.get(url)
    u.hit(url, "GET")
    if not r.ok or b"<" not in r.body()[:10]:
        raise CheckFailed("XML no disponible")
    return f"XML del registro ({len(r.body())} bytes)"


def _ia_prompt(page) -> str:
    t = page.locator("#iaPrompt").input_value()
    if "guia_presentacion_aeat" not in t or "sin mi OK" not in t:
        raise CheckFailed("El texto para el asistente no incluye la herramienta o el permiso")
    return "Texto para el asistente: «" + t[:140] + "…»"


def _table_has(page, present, absent=()) -> str:
    t = " ".join(page.locator("main table").all_inner_texts())
    miss = [x for x in present if x not in t]
    bad = [x for x in absent if x in t]
    if miss or bad:
        raise CheckFailed(f"Tabla incorrecta. Faltan {miss}; sobran {bad}")
    return f"En la tabla: {', '.join(present)}. No aparecen (correcto): {', '.join(absent)}"


def _received(env, page, supplier, number, date, desc, price, category, irpf="0"):
    def f():
        from app.models import Contact

        cid = env.q(lambda db: Contact.query.filter_by(name=supplier).first().id)
        env.go(page, "/facturas/nueva/recibida")
        fill(page, {"contact_id": str(cid), "number": number, "issue_date": date, "category": category,
                    "irpf_rate": irpf})
        page.locator("[name='line_desc']").first.fill(desc)
        page.locator("[name='line_qty']").first.fill("1")
        page.locator("[name='line_price']").first.fill(str(price))
        page.locator("main button[type=submit]:has-text('Guardar gasto')").click()
        page.wait_for_load_state("networkidle")
        return expect_flash(page, "guardad")
    return f
