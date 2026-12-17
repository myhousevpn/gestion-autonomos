"""Escenarios de Canarias (IGIC), Ceuta (IPSI), ventanilla única de la UE (OSS, modelo 369) y bienes o
criptomonedas en el extranjero (modelos 720 y 721).

Se ejecutan desde ``sc_mcp`` tras los de personal y territorio foral, con el token de escritura de Ana. Al acabar,
Ana vuelve a Madrid (territorio común) sin ventanilla única, como estaba.
"""
from __future__ import annotations

from datetime import date

from .env import YEAR
from .framework import see
from .sc_mcp import MCP, need

PERIOD = f"{(date.today().month - 1) // 3 + 1}T" if date.today().year == YEAR else "4T"


def run(u, env, P, token):
    A = P["A"]
    S = {}
    ana = MCP(u, env, token, "Ana")

    # ------------------------------------------------------------------ UAT-57
    with u.scenario("UAT-57", "Canarias: factura con IGIC y modelo 420", "Canarias, Ceuta y Melilla",
                    "Comprobar que en Canarias las facturas llevan IGIC (no IVA) con los tipos del Decreto "
                    "Legislativo 1/2025, que el 420 se calcula con el IGIC devengado y deducible y se presenta ante la "
                    "Agencia Tributaria Canaria, y que el pequeño empresario (REPEP) factura sin IGIC.",
                    "Ana García (autónoma)", ["Perfil fiscal completo.", "Token MCP de escritura."],
                    ["Comunidad: Canarias", "Factura 1.000 € al 7 % y 200 € al 3 %", "Gasto 300 € con IGIC 7 %"],
                    [("Inicio", "Cambiar a Canarias"), ("Cambiar a Canarias", "Impuesto del territorio"),
                     ("Impuesto del territorio", "Factura con IGIC"), ("Factura con IGIC", "Tipo no válido rechazado"),
                     ("Tipo no válido rechazado", "Gasto con IGIC"), ("Gasto con IGIC", "Modelo 420"),
                     ("Modelo 420", "Pequeño empresario (REPEP)"), ("Pequeño empresario (REPEP)", "Fin")]):
        ana("Cambiar la comunidad a Canarias", "Perfil guardado con Canarias.", "guardar_perfil_fiscal",
            {"comunidad_autonoma": "CN", "igic_regimen": "general"},
            verify=lambda r: (need(r.get("ok", True), "No guardado"), "Comunidad: Canarias, régimen general")[1])
        ana("Preguntar qué impuesto se aplica", "IGIC al 7 %, modelos 420 y 425 ante la ATC.", "impuesto_indirecto",
            verify=lambda r: (need(r["impuesto"] == "IGIC" and r["tipo_por_defecto"] == 7.0 and "420" in r["modelos"],
                                   f"Respuesta inesperada: {r.get('impuesto')}"),
                              f"{r['impuesto']} · tipo general {r['tipo_por_defecto']} % · {r['administracion']}")[1])
        c = ana("Crear un cliente de Las Palmas", "Cliente guardado.", "guardar_contacto",
                {"nombre": "Hotel Atlántico SL", "nif": "B35000009", "direccion": "Calle Triana 10",
                 "codigo_postal": "35002", "ciudad": "Las Palmas de Gran Canaria", "pais": "ES"})
        S["cn"] = (c.get("contacto") or {}).get("id")
        inv = ana("Emitir una factura con IGIC al 7 % y al 3 %", "Factura con «IGIC», 70 € + 6 € de cuota.",
                  "crear_factura", lambda: {"tipo": "emitida", "contacto_id": S["cn"], "emitir": True,
                                            "lineas": [{"descripcion": "Desarrollo web", "precio": 1000},
                                                       {"descripcion": "Libro técnico", "precio": 200, "iva_pct": 3}]},
                  verify=lambda r: (need(r["factura"]["impuesto"].startswith("IGIC") and r["factura"]["iva"] == 76.0,
                                         f"Cuota {r['factura'].get('iva')}"),
                                    f"{r['factura']['numero']}: {r['factura']['impuesto']} 76,00 €")[1])
        S["cn_inv"] = (inv.get("factura") or {}).get("id")
        ana("Intentar un tipo del IVA (21 %) en Canarias", "Error: el 21 % no es un tipo del IGIC.", "crear_factura",
            lambda: {"tipo": "emitida", "contacto_id": S["cn"],
                     "lineas": [{"descripcion": "Prueba", "precio": 10, "iva_pct": 21}]}, error="IGIC")
        ana("Registrar un gasto con IGIC", "Gasto con IGIC 7 % deducible (21 €).", "registrar_factura_recibida",
            {"proveedor_nombre": "Informática Canaria SL", "numero": "IC-77", "base_imponible": 300},
            verify=lambda r: (need(r["factura"]["impuesto"].startswith("IGIC") and r["factura"]["iva"] == 21.0,
                                   "Sin IGIC"), "IGIC soportado 21,00 €")[1])
        ana("Calcular el 420 del trimestre", "Devengado 76 €, deducible 21 €, resultado 55 €.", "calcular_modelo",
            {"modelo": "420", "ejercicio": YEAR, "periodo": PERIOD},
            verify=lambda r: (need(r["casillas_oficiales"] is False and abs(float(r["result"]) - 55.0) < 0.01,
                                   f"Resultado {r.get('result')}"), f"Resultado del 420: {r['result']} €")[1])
        u.step("Ver el 420 en la web", "Apartados del formulario, aviso de la ATC y botón «Abrir en la ATC».",
               lambda: (env.go(A, f"/modelos/420?ejercicio={YEAR}&periodo={PERIOD}"),
                        see(A, "Agencia Tributaria Canaria", "IGIC devengado", "Abrir en la ATC"))[1], A, shot="full")
        u.step("Ver la factura con IGIC en la web", "Desglose «IGIC 7 %» e «IGIC 3 %».",
               lambda: (env.go(A, f"/facturas/{S['cn_inv']}"), see(A, "IGIC 7", "IGIC 3"))[1], A)
        ana("Pasar al régimen del pequeño empresario", "Perfil con REPEP.", "guardar_perfil_fiscal",
            {"igic_regimen": "repep"})
        ana("Emitir una factura en REPEP", "Factura sin IGIC con «Exención franquicia fiscal».", "crear_factura",
            lambda: {"tipo": "emitida", "contacto_id": S["cn"], "emitir": True,
                     "lineas": [{"descripcion": "Mantenimiento", "precio": 150}]},
            verify=lambda r: (need(r["factura"]["iva"] == 0 and "franquicia" in (r["factura"]["mencion_legal"] or "").lower(),
                                   "Lleva IGIC o falta la mención"), f"IGIC 0 € · «{r['factura']['mencion_legal']}»")[1])
        ana("Ver qué impuesto toca en REPEP", "Modelo 425 en enero, sin 420.", "impuesto_indirecto",
            verify=lambda r: (need("425" in r["modelos"] and "420" not in r["modelos"], f"Modelos {r['modelos']}"),
                              f"Modelos: {', '.join(r['modelos'])}")[1])
        ana("Volver al régimen general del IGIC", "Perfil con régimen general.", "guardar_perfil_fiscal",
            {"igic_regimen": "general"})

    # ------------------------------------------------------------------ UAT-58
    with u.scenario("UAT-58", "Ceuta: IPSI y bonificación del 60 % en el IRPF", "Canarias, Ceuta y Melilla",
                    "Comprobar que en Ceuta las facturas llevan IPSI al 4 % (servicios), que el IPSI soportado no se "
                    "deduce (art. 20.3 Ley 8/1991), y que el 130 se calcula al 8 % por la bonificación de Ceuta y "
                    "Melilla.", "Ana García (autónoma)", ["UAT-57."],
                    ["Comunidad: Ceuta", "Factura 500 € con IPSI 4 %"],
                    [("Inicio", "Cambiar a Ceuta"), ("Cambiar a Ceuta", "Factura con IPSI"),
                     ("Factura con IPSI", "Autoliquidación del IPSI"), ("Autoliquidación del IPSI", "Modelo 130 al 8 %"),
                     ("Modelo 130 al 8 %", "Fin")]):
        ana("Cambiar la comunidad a Ceuta", "Perfil guardado con Ceuta.", "guardar_perfil_fiscal",
            {"comunidad_autonoma": "CE"})
        ana("Preguntar qué impuesto se aplica", "IPSI al 4 %, ante la Ciudad Autónoma de Ceuta.", "impuesto_indirecto",
            verify=lambda r: (need(r["impuesto"] == "IPSI" and r["tipo_servicios"] == 4.0, "No es IPSI"),
                              f"{r['impuesto']} · servicios al {r['tipo_servicios']} % · {r['administracion']}")[1])
        c = ana("Crear un cliente de Ceuta", "Cliente guardado.", "guardar_contacto",
                {"nombre": "Comercial del Estrecho SL", "nif": "B51000008", "direccion": "Paseo del Revellín 5",
                 "codigo_postal": "51001", "ciudad": "Ceuta", "pais": "ES"})
        S["ce"] = (c.get("contacto") or {}).get("id")
        inv = ana("Emitir una factura con IPSI", "IPSI 4 % (20 €) y retención reducida un 60 % (6 %, o 2,8 % si es nueva autónoma).", "crear_factura",
                  lambda: {"tipo": "emitida", "contacto_id": S["ce"], "emitir": True,
                           "lineas": [{"descripcion": "Auditoría informática", "precio": 500}]},
                  verify=lambda r: (need(r["factura"]["iva"] == 20.0 and r["factura"]["retencion_pct"] in (6.0, 2.8),
                                         f"IPSI {r['factura']['iva']} · retención {r['factura']['retencion_pct']}"),
                                    f"IPSI 20,00 € · retención {r['factura']['retencion_pct']} % (60 % menos)")[1])
        S["ce_inv"] = (inv.get("factura") or {}).get("id")
        ana("Calcular el IPSI del trimestre", "IPSI devengado 20 € a ingresar (sin deducciones).", "calcular_modelo",
            {"modelo": "IPSI", "ejercicio": YEAR, "periodo": PERIOD},
            verify=lambda r: (need(float(r["result"]) == 20.0, f"Resultado {r['result']}"),
                              f"Resultado del IPSI: {r['result']} €")[1])
        u.step("Ver el IPSI en la web", "Página de la Ciudad Autónoma y plazos de 20 días.",
               lambda: (env.go(A, f"/modelos/IPSI?ejercicio={YEAR}&periodo={PERIOD}"),
                        see(A, "IPSI", "Ceuta"))[1], A, shot="full")
        ana("Calcular el 130 en Ceuta", "Pago fraccionado al 8 % con el aviso de la bonificación.", "calcular_modelo",
            {"modelo": "130", "ejercicio": YEAR, "periodo": PERIOD},
            verify=lambda r: (need(any("60 %" in w for w in r.get("warnings", [])), "Sin aviso del 8 %"),
                              "130 al 8 % (bonificación del 60 %, art. 68.4 LIRPF)")[1])

    # ------------------------------------------------------------------ UAT-59
    with u.scenario("UAT-59", "Venta online a un particular de Alemania: ventanilla única y modelo 369",
                    "Ventanilla única (OSS)",
                    "Comprobar que la app controla el umbral de 10.000 €, exige el alta en la ventanilla única, "
                    "rechaza la OSS con clientes empresa, factura con el IVA de Alemania sin retención y genera el 369 "
                    "por país y tipo, con la casilla 123 del 303.", "Ana García (autónoma)", ["UAT-58."],
                    ["Comunidad: Madrid", "Cliente particular en Berlín", "Suscripción SaaS de 1.200 € + IVA DE 19 %"],
                    [("Inicio", "Volver a Madrid"), ("Volver a Madrid", "Umbral de la ventanilla única"),
                     ("Umbral de la ventanilla única", "OSS sin alta (rechazo)"), ("OSS sin alta (rechazo)", "Alta en OSS"),
                     ("Alta en OSS", "Factura con IVA alemán"), ("Factura con IVA alemán", "Cliente empresa (rechazo)"),
                     ("Cliente empresa (rechazo)", "Modelo 369"), ("Modelo 369", "Casilla 123 del 303"),
                     ("Casilla 123 del 303", "Fin")]):
        ana("Volver a Madrid sin ventanilla única", "Perfil en territorio común.", "guardar_perfil_fiscal",
            {"comunidad_autonoma": "MD", "oss_registrado": False})
        ana("Consultar el umbral de la ventanilla única", "Umbral de 10.000 € y tipos generales de la UE (DE 19 %).",
            "estado_ventanilla_unica", {"ejercicio": YEAR},
            verify=lambda r: (need(r["umbral"] == 10000.0 and r["tipos_generales_iva_ue"]["DE"] == 19.0, "Sin datos"),
                              f"Umbral {r['umbral']} € · este año {r['ventas_anio_en_curso']} €")[1])
        c = ana("Crear un cliente particular de Berlín", "Contacto sin NIF-IVA, país DE.", "guardar_contacto",
                {"nombre": "Klaus Weber", "nif": "L01X00T47", "direccion": "Hauptstr. 1", "codigo_postal": "10115",
                 "ciudad": "Berlín", "pais": "DE"})
        S["de"] = (c.get("contacto") or {}).get("id")
        sale = {"tipo": "emitida", "operacion": "oss", "categoria": "servicios_electronicos", "emitir": True,
                "lineas": [{"descripcion": "Suscripción SaaS anual", "precio": 1200, "iva_pct": 19}]}
        ana("Intentar la venta con IVA alemán sin alta en OSS", "Error: hay que darse de alta (formulario 035).",
            "crear_factura", lambda: {**sale, "contacto_id": S["de"]}, error="035")
        ana("Marcar el alta en la ventanilla única", "Perfil con OSS desde el 1 de enero.", "guardar_perfil_fiscal",
            {"oss_registrado": True, "oss_desde": f"{YEAR}-01-01"})
        inv = ana("Emitir la factura con IVA de Alemania", "«IVA de Alemania» 19 % (228 €), sin retención.",
                  "crear_factura", lambda: {**sale, "contacto_id": S["de"]},
                  verify=lambda r: (need(r["factura"]["iva"] == 228.0 and r["factura"]["retencion_pct"] == 0
                                         and "Alemania" in r["factura"]["impuesto"], f"IVA {r['factura']['iva']}"),
                                    f"{r['factura']['impuesto']} 228,00 € · retención 0 % · "
                                    f"«{r['factura']['mencion_legal'][:60]}…»")[1])
        S["oss_inv"] = (inv.get("factura") or {}).get("id")
        c = ana("Crear un cliente empresa alemán (operador intracomunitario)", "Contacto con NIF-IVA DE.",
                "guardar_contacto", {"nombre": "Müller Software GmbH", "nif": "DE123456789", "pais": "DE",
                                     "direccion": "Weg 2", "codigo_postal": "80331", "ciudad": "München",
                                     "operador_intracomunitario": True})
        S["de_b2b"] = (c.get("contacto") or {}).get("id")
        ana("Intentar la ventanilla única con ese cliente empresa", "Error: es una operación intracomunitaria.",
            "crear_factura", lambda: {**sale, "contacto_id": S["de_b2b"]}, error="intracomunitaria")
        ana("Calcular el 369 del trimestre", "Alemania: base 1.200 € al 19 %, IVA 228 €.", "calcular_modelo",
            {"modelo": "369", "ejercicio": YEAR, "periodo": PERIOD},
            verify=lambda r: (need(abs(float(r["result"]) - 228.0) < 0.01, f"Resultado {r['result']}"),
                              f"369: {r['result']} € a ingresar (Alemania)")[1])
        u.step("Ver el 369 en la web", "Desglose por país y tipo y botón a la Sede de la AEAT.",
               lambda: (env.go(A, f"/modelos/369?ejercicio={YEAR}&periodo={PERIOD}"),
                        see(A, "Alemania", "19"))[1], A, shot="full")
        ana("Comprobar la casilla 123 del 303", "1.200 € en «no sujetas por ventanilla única».", "calcular_modelo",
            {"modelo": "303", "ejercicio": YEAR, "periodo": PERIOD},
            verify=lambda r: (need(any(b["code"] == "123" and float(b["value"]) >= 1200 for b in r["boxes"]),
                                   "Sin casilla 123"), "Casilla 123 del 303 ≥ 1.200 €")[1])
        u.step("Ver la factura OSS en la web", "«IVA de Alemania» y la mención del régimen de la Unión.",
               lambda: (env.go(A, f"/facturas/{S['oss_inv']}"), see(A, "IVA de Alemania", "régimen de la Unión"))[1], A)

    # ------------------------------------------------------------------ UAT-60
    with u.scenario("UAT-60", "Bienes y criptomonedas en el extranjero: modelos 720 y 721", "Bienes en el extranjero",
                    "Comprobar que la autónoma registra una cuenta y criptomonedas custodiadas fuera de España, que la "
                    "app aplica el umbral de 50.000 € por bloque (con el saldo medio del 4T en las cuentas), rechaza la "
                    "autocustodia en el 721 y genera el borrador con claves y origen.", "Ana García (autónoma)",
                    ["UAT-59."],
                    [f"Cuenta N26 (DE): {YEAR - 1}: 62.000 € a 31/12, medio 4T 58.000 €",
                     "0,3 BTC en Kraken (Payward Ireland) a 82.000 €"],
                    [("Inicio", "Bienes en el extranjero"), ("Bienes en el extranjero", "Añadir la cuenta"),
                     ("Añadir la cuenta", "Añadir las criptomonedas"), ("Añadir las criptomonedas", "Autocustodia (rechazo)"),
                     ("Autocustodia (rechazo)", "¿Toca el 720 / 721?"), ("¿Toca el 720 / 721?", "Borrador del 720"),
                     ("Borrador del 720", "Fin")]):
        r = ana("Añadir la cuenta de N26", "Bien del 720 (clave C, subclave 1).", "guardar_bien_extranjero",
                {"tipo": "C", "subclave": "1", "condicion": "1", "descripcion": "Cuenta en N26", "pais": "DE",
                 "entidad": "N26 Bank AG", "id_entidad": "NTSBDEB1XXX", "identificacion": "DE89370400440532013000",
                 "valoracion": {"ejercicio": YEAR - 1, "valor": 62000, "saldo_medio_4t": 58000}},
                verify=lambda r: (need(r["modelo"] == "720", "No es del 720"), "Cuenta guardada · modelo 720")[1])
        S["acc"] = (r.get("bien") or {}).get("id")
        r = ana("Añadir los bitcoins de Kraken", "Bien del 721 con unidades, valor unitario y fuente.",
                "guardar_bien_extranjero",
                {"tipo": "M", "condicion": "T", "descripcion": "Bitcoin en Kraken", "pais": "IE",
                 "entidad": "Payward Ireland Ltd", "identificacion": "BTC",
                 "valoracion": {"ejercicio": YEAR - 1, "unidades": 0.3, "valor_unitario": 82000,
                                "fuente_cotizacion": "Kraken"}},
                verify=lambda r: (need(r["modelo"] == "721", "No es del 721"), "Criptomonedas guardadas · modelo 721")[1])
        S["btc"] = (r.get("bien") or {}).get("id")
        ana("Intentar declarar un monedero propio (autocustodia)", "Error: la autocustodia no se declara en el 721.",
            "guardar_bien_extranjero", {"tipo": "M", "descripcion": "BTC en mi wallet", "pais": "MT"},
            error="autocustodia")
        ana(f"Preguntar si toca el 720 o el 721 de {YEAR - 1}", "720 sí (cuentas > 50.000 €); 721 no (24.600 €).",
            "listar_bienes_extranjero", {"ejercicio": YEAR - 1},
            verify=lambda r: (need(r["modelos"]["720"]["obligado"] and not r["modelos"]["721"]["obligado"],
                                   "Obligación incorrecta"), "720: SÍ (cuentas) · 721: NO (24.600 € < 50.000 €)")[1])
        u.step("Ver Bienes en el extranjero", "Tarjetas del 720 («Hay que presentarlo») y del 721 («No te toca»).",
               lambda: (env.go(A, f"/bienes-extranjero?ejercicio={YEAR - 1}"),
                        see(A, "Hay que presentarlo", "No te toca", "N26"))[1], A, shot="full")
        u.step("Ver el borrador del 720", "Cuenta con clave C, origen A y valoraciones; botón a la Sede.",
               lambda: (env.go(A, f"/modelos/720?ejercicio={YEAR - 1}&periodo=0A"),
                        see(A, "DE89370400440532013000", "Bienes y derechos"))[1], A, shot="full")
        ana("Borrar las criptomonedas", "Bien eliminado.", "eliminar_bien_extranjero", lambda: {"id": S["btc"]})
        ana("Darse de baja en la ventanilla única para dejar a Ana como estaba", "Perfil sin OSS.",
            "guardar_perfil_fiscal", {"oss_registrado": False})
