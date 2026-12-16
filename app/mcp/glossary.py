"""Glosario de parámetros, descripciones que faltaban y acciones irreversibles del MCP.

Se aplica al final del registro de herramientas: todo parámetro sin descripción recibe la de este glosario, de
modo que una IA sepa siempre qué poner. ``tests/test_mcp_quality.py`` comprueba que no queda ninguno sin explicar.
"""
from __future__ import annotations

PARAMS = {
    "id": "Identificador del elemento (lo devuelven las herramientas listar_* u obtener_*)",
    "anio": "Año (por defecto, el actual)",
    "mes": "Mes, de 1 a 12 (por defecto, el actual)",
    "ejercicio": "Ejercicio fiscal (año), p. ej. 2026",
    "periodo": "Periodo del modelo: 1T, 2T, 3T, 4T, 0A (anual) o 01-12 (mensual)",
    "trimestre": "Trimestre: 1, 2, 3 o 4",
    "dias": "Número de días",
    "limite": "Máximo de resultados a devolver",
    "texto": "Texto a buscar (nombre, NIF, número o concepto)",
    "buscar": "Texto a buscar",
    "notas": "Notas internas (no salen en documentos oficiales)",
    "concepto": "Concepto o descripción breve",
    "descripcion": "Descripción",
    "importe": "Importe en euros (punto decimal, p. ej. 120.50)",
    "base": "Base de cotización en euros",
    "base_imponible": "Base imponible en euros (sin IVA)",
    "retencion": "Retención de IRPF aplicada, en euros",
    "retencion_irpf_pct": "Porcentaje de retención de IRPF (15 general, 7 los tres primeros años, 0 a particulares)",
    "deducible_pct": "Porcentaje deducible del gasto (100 si es solo de la actividad)",
    "porcentaje_deducible": "Porcentaje deducible del gasto (100 si es solo de la actividad)",
    "forma_pago": "Forma de pago: transferencia, tarjeta, efectivo, domiciliación…",
    "mencion_legal": "Mención legal obligatoria cuando no hay IVA (p. ej. «Operación exenta, art. 20 LIVA» o "
                     "«Inversión del sujeto pasivo»). Si la dejas vacía, la app pone la que corresponde",
    "lineas": "Líneas: [{descripcion, cantidad, precio, iva_pct, descuento_pct}] (precio sin IVA)",
    "contacto_id": "Cliente o proveedor (id de listar_contactos)",
    "cliente_id": "Cliente (id de listar_contactos)",
    "factura_id": "Factura (id de listar_facturas)",
    "serie_id": "Serie de facturación (vacío = la predeterminada)",
    "inmueble_id": "Inmueble (id de listar_inmuebles)",
    "contrato_id": "Contrato de alquiler (id de obtener_inmueble)",
    "trabajador_id": "Trabajador (id de resumen_personal)",
    "nombre_fichero": "Nombre del fichero adjunto, con su extensión (p. ej. ticket.jpg)",
    "contenido_base64": "Contenido del fichero adjunto en Base64",
    "categoria": "Categoría (ver guia_deducibilidad o guia_gastos_alquiler)",
    "comercio": "Nombre del comercio o proveedor",
    "nif_comercio": "NIF del comercio (necesario para deducir el IVA)",
    "proveedor": "Nombre del proveedor",
    "nif_proveedor": "NIF del proveedor",
    "proveedor_nombre": "Nombre o razón social del proveedor",
    "proveedor_nif": "NIF del proveedor",
    "numero": "Número de la factura del proveedor",
    "etiquetas": "Etiquetas separadas por comas",
    "gastos": "Lista de gastos con los mismos campos que registrar_gasto",
    "operacion": "ingresos, gastos o ambos",
    "nombre": "Nombre",
    "nombre_fiscal": "Nombre y apellidos o razón social, tal como figura en Hacienda",
    "nombre_comercial": "Nombre comercial que sale en las facturas (opcional)",
    "nombre_pila": "Nombre de pila",
    "apellidos": "Apellidos",
    "nif": "NIF o CIF",
    "email": "Correo electrónico",
    "email_facturacion": "Correo que sale en las facturas",
    "telefono": "Teléfono",
    "direccion": "Dirección (calle y número)",
    "codigo_postal": "Código postal",
    "municipio": "Municipio",
    "ciudad": "Ciudad",
    "provincia": "Provincia",
    "iban": "Cuenta bancaria (IBAN) que sale en las facturas",
    "actividad": "Descripción de la actividad",
    "epigrafe_iae": "Epígrafe del IAE de la actividad (p. ej. 763 programadores)",
    "irpf_default_rate": "Retención por defecto en tus facturas (%)",
    "rendimiento_neto_anterior": "Rendimiento neto de la actividad del año anterior (para el 130 y la tarifa de cuotas)",
    "codigo": "Código corto de la serie (p. ej. A, R para rectificativas)",
    "formato": "Formato del número, p. ej. {serie}{anio}-{n:04d}",
    "color_principal": "Color de las cabeceras y totales de tus facturas y presupuestos en PDF, en hexadecimal (#1e3a5f)",
    "color_secundario": "Color secundario (reservado; no cambia la estética de la app)",
    "color_acento": "Color de acento (reservado; no cambia la estética de la app)",
    "pie_factura": "Texto al pie de las facturas",
    "dias_aviso": "Días de antelación para los avisos de plazos",
    "confirmacion": "Escribe exactamente el texto que pide la herramienta, después de que el usuario diga que sí",
    "csv": "Código seguro de verificación (CSV) del justificante de la AEAT",
    "numero_justificante": "Número de justificante de la presentación",
    "cuenta": "Número de cuenta o subcuenta del PGC (p. ej. 629 o 6290001)",
    "apuntes": "Apuntes: [{cuenta, debe, haber, descripcion}]; el debe y el haber deben cuadrar",
    "documento": "Referencia del documento justificante",
    "desde_n": "Primer número de asiento a mostrar",
    "titularidad_pct": "Porcentaje de propiedad que tiene el usuario (100 si es solo suyo)",
    "valor_catastral": "Valor catastral total (recibo del IBI)",
    "valor_catastral_construccion": "Valor catastral de la construcción (recibo del IBI)",
    "amortizacion_pct": "Porcentaje de amortización anual (3 % general)",
    "amortizacion_anterior": "Amortización acumulada de años anteriores (€)",
    "arrendatario": "Nombre del inquilino",
    "nif_arrendatario": "NIF del inquilino",
    "renta_mensual": "Renta mensual en euros",
    "reduccion_manual_pct": "Reducción por alquiler de vivienda (%) si quieres fijarla a mano",
    "generar_rentas_ejercicio": "Año del que generar las rentas mensuales previstas",
    "ejercicio_origen": "Año en que se originó el importe pendiente",
    "numero_afiliacion": "Número de afiliación a la Seguridad Social",
    "rendimientos_previstos_mes": "Rendimientos netos previstos al mes (para elegir tramo de cuota)",
    "base_elegida": "Base de cotización elegida (€/mes)",
    "anio_nacimiento": "Año de nacimiento del trabajador",
    "atep_pct": "Tipo de accidentes de trabajo (%): 1,50 en oficinas",
    "grupo_cotizacion": "Grupo de cotización (1 a 11)",
    "horas_semana": "Horas semanales",
    "num_pagas": "Pagas al año (normalmente 14)",
    "salario_bruto_anual": "Salario bruto anual en euros",
    "irpf_tipo_fijo": "Tipo de IRPF fijo (%), si no se quiere el cálculo oficial",
    "retribucion_anual": "Retribución bruta anual prevista (€)",
    "cotizaciones_anuales": "Cotizaciones del trabajador al año (€); vacío = 6,5 % de la retribución",
    "anticipo": "Anticipo ya pagado este mes que se descuenta (€)",
    "horas_extra": "Importe de horas extraordinarias (€)",
    "horas_extra_fm": "Importe de horas extraordinarias por fuerza mayor (€)",
    "incentivos": "Incentivos o comisiones del mes (€)",
    "otros_devengos": "Otros conceptos a cobrar: [{concepto, importe, cotiza, tributa}]",
    "otras_deducciones": "Otros descuentos: [{concepto, importe}] (p. ej. embargo ya calculado)",
    "it_base_reguladora_diaria": "Base reguladora diaria de la baja (€/día); vacío = la calcula la app",
    "variables_por_contrato": "Ajustes por contrato: {id_contrato: {horas_extra, incentivos, dias, anticipo, "
                              "it_inicio, it_fin, it_tipo}}",
    "fecha_baja": "Último día trabajado (AAAA-MM-DD)",
    "vacaciones_disfrutadas": "Días de vacaciones ya disfrutados este año",
    "preaviso_no_dado_dias": "Días de preaviso que no se respetaron (se pagan)",
    "fecha_pago": "Fecha de pago AAAA-MM-DD (vacío = hoy)",
    "referencia": "Referencia del recibo",
    "dia": "Día trabajado (AAAA-MM-DD; vacío = hoy)",
    "entrada": "Hora de entrada HH:MM",
    "salida": "Hora de salida HH:MM",
    "pausa_minutos": "Minutos de descanso que no cuentan como trabajo",
    "rendimiento_penultimo": "Rendimiento neto de la actividad del penúltimo año (pago fraccionado foral)",
    "licencia_ticketbai": "Licencia TicketBAI del software (la da la Hacienda Foral al inscribirlo)",
    "nif_desarrollador": "NIF de la entidad que desarrolla o mantiene el software",
    "motivo": "Motivo, en una frase",
}

DESCRIPTIONS = {
    "marcar_presupuesto_enviado": "Marca el presupuesto como enviado al cliente (queda pendiente de respuesta).",
    "facturar_presupuesto": "Crea la factura de un presupuesto aceptado, en borrador o emitida si emitir_factura=true "
                            "(emitir es irreversible: confirma antes con el usuario).",
    "rechazar_presupuesto": "Marca el presupuesto como rechazado por el cliente, con su motivo.",
    "duplicar_presupuesto": "Crea una copia en borrador del presupuesto para reutilizarlo.",
    "eliminar_documento": "Borra un documento de la biblioteca (no se pueden borrar los vinculados a facturas emitidas).",
    "editar_ingreso_inmueble": "Modifica un ingreso de alquiler (envía solo lo que cambia).",
    "editar_gasto_inmueble": "Modifica un gasto de un inmueble (envía solo lo que cambia).",
    "generar_cuotas_ss": "Crea las 12 cuotas de autónomos previstas del año con la base elegida.",
    "editar_pago_ss": "Modifica una cuota o pago de autónomos (importe, base, fechas).",
    "eliminar_pago_ss": "Borra una cuota o pago de autónomos registrado por error.",
    "eliminar_gasto": "Borra un gasto de Mis gastos (si era un error; no afecta a facturas emitidas).",
    "eliminar_presupuesto": "Borra un presupuesto que no se ha facturado (los facturados se conservan).",
    "vincular_documento": "Asocia un documento (PDF o imagen) a una factura; con factura_id vacío lo desvincula.",
    "obtener_registro_verifactu": "Detalle de un registro Verifactu: huella encadenada, QR y XML.",
    "deshacer_pago_ss": "Vuelve a dejar como prevista una cuota de autónomos marcada como pagada por error.",
    "obtener_asiento": "Detalle de un asiento contable con sus apuntes (cuenta, debe, haber).",
    "eliminar_subcuenta": "Borra una subcuenta propia del plan contable que no tenga apuntes.",
    "listar_nominas": "Nóminas de un mes (todas las de los trabajadores) con sus totales: bruto, líquido, IRPF y "
                      "coste para la empresa.",
    "eliminar_nomina": "Borra una nómina en borrador (las confirmadas no se pueden borrar: se conservan 4 años).",
}

# Acciones que no se pueden deshacer o que presentan algo ante un organismo: el cliente MCP pide confirmación
IRREVERSIBLE = {"emitir_factura", "activar_verifactu", "enviar_verifactu", "cerrar_ejercicio", "enviar_ticketbai",
                "facturar_presupuesto", "extinguir_contrato_laboral"}


def apply(tools: dict) -> None:
    for name, t in tools.items():
        if not t.description and name in DESCRIPTIONS:
            t.description = DESCRIPTIONS[name]
        elif name in DESCRIPTIONS and len(t.description) < 40:
            t.description = DESCRIPTIONS[name]
        for key, prop in t.schema.get("properties", {}).items():
            if not prop.get("description") and key in PARAMS:
                prop["description"] = PARAMS[key]
        if name in IRREVERSIBLE:
            t.destructive = True
            if "irreversible" not in t.description.lower() and "confirm" not in t.description.lower():
                t.description += " Irreversible: pide confirmación al usuario antes."
