"""Escenarios web 3: administración de usuarios, primer acceso de un usuario nuevo y empresa (SL) con
contabilidad del PGC de pymes, cierre del ejercicio y modelos del Impuesto sobre Sociedades."""
from __future__ import annotations

import re

import pyotp

from .env import PASSWORDS, YEAR, make_pdf
from .framework import CheckFailed, expect_flash, fill, see
from .sc_web_a import _download

ANA, BRUNO, CARLA = "ana@uat.es", "bruno@uat.es", "carla@uat.es"


def _row(page, email):
    return page.locator(f"tbody tr:has-text('{email}')").first


def _role(page, role) -> str:
    with page.expect_navigation():
        _row(page, CARLA).locator("select[name='role']").select_option(role)
    page.wait_for_load_state("networkidle")
    return expect_flash(page, "Rol actualizado")


def _temp_password(page) -> str:
    t = " ".join(page.locator(".alert").all_inner_texts())
    m = re.search(r":\s*(\S{10,})\s*$", t.strip()) or re.search(r"temporal[^:]*:\s*(\S+)", t)
    if not m:
        raise CheckFailed(f"No se muestra la contraseña temporal: {t}")
    return m.group(1).strip()


def _export(env, u, page, path, kind) -> str:
    r = page.request.get(env.base + path)
    u.hit(env.base + path, "GET")
    body = r.body()
    if not r.ok:
        raise CheckFailed(f"{path} → {r.status}")
    if kind == "pdf" and not body.startswith(b"%PDF-"):
        raise CheckFailed("No es un PDF")
    if kind == "xlsx" and not body.startswith(b"PK"):
        raise CheckFailed("No es un Excel")
    return f"{path.split('/')[-1].split('?')[0]} ({len(body)} bytes)"


def run(u, env, P):
    A, B, C = P["A"], P["B"], P["C"]
    temp = {}

    # ------------------------------------------------------------------ UAT-27
    with u.scenario("UAT-27", "Administración de usuarios y auditoría", "Administración",
                    "Comprobar que la administradora da de alta usuarios con contraseña temporal, cambia su rol, los "
                    "desactiva, restablece contraseña y 2FA, elimina cuentas sin facturas y consulta la auditoría.",
                    "Ana García (administradora)", ["Ana con rol administrador y sesión iniciada."],
                    [f"Usuario nuevo 1: Bruno Martín · {BRUNO} (rol usuario)",
                     f"Usuario nuevo 2: Carla Ruiz · {CARLA} (se usa para las pruebas y se elimina)"],
                    [("Inicio", "Administración → Usuarios"), ("Administración → Usuarios", "Crear usuario"),
                     ("Crear usuario", "Contraseña temporal"), ("Contraseña temporal", "¿Qué hacer con la cuenta?"),
                     ("¿Qué hacer con la cuenta?", "Cambiar rol", "Rol"),
                     ("¿Qué hacer con la cuenta?", "Desactivar / activar", "Bloquear"),
                     ("¿Qué hacer con la cuenta?", "Nueva contraseña o 2FA", "Olvido"),
                     ("¿Qué hacer con la cuenta?", "Eliminar (si no tiene facturas)", "Baja"),
                     ("Cambiar rol", "Auditoría"), ("Desactivar / activar", "Auditoría"),
                     ("Nueva contraseña o 2FA", "Auditoría"), ("Eliminar (si no tiene facturas)", "Auditoría"),
                     ("Auditoría", "Fin")]):
        u.step("Abrir Administración → Usuarios", "Lista de usuarios con rol, 2FA y estado.",
               lambda: (env.go(A, "/admin/usuarios"), see(A, ANA))[1], A)

        def create(name, email, key):
            def f():
                env.go(A, "/admin/usuarios")
                fill(A, {"name": name, "email": email, "role": "user"}, "form[action$='/usuarios/nuevo']")
                A.locator("form[action$='/usuarios/nuevo'] button").click()
                A.wait_for_load_state("networkidle")
                temp[key] = _temp_password(A)
                return expect_flash(A, "Usuario creado").split("temporal")[0] + "temporal mostrada una sola vez»"
            return f
        u.step("Crear el usuario Bruno Martín", "Usuario creado con contraseña temporal (se muestra una vez).",
               create("Bruno Martín", BRUNO, "bruno"), A)
        u.step("Crear la usuaria Carla Ruiz", "Usuaria creada con contraseña temporal.",
               create("Carla Ruiz", CARLA, "carla"), A)
        u.step("Intentar crear otra vez el mismo e-mail", "Aviso: ya existe un usuario con ese e-mail.",
               lambda: (fill(A, {"name": "Copia", "email": CARLA}, "form[action$='/usuarios/nuevo']"),
                        A.locator("form[action$='/usuarios/nuevo'] button").click(), A.wait_for_load_state(),
                        expect_flash(A, "Ya existe"))[3], A)
        u.step("Hacer administradora a Carla", "Rol actualizado.",
               lambda: _role(A, "admin"), A)
        u.step("Devolver a Carla al rol de usuario", "Rol actualizado.",
               lambda: _role(A, "user"), A)
        u.step("Desactivar a Carla", "Usuario desactivado.",
               lambda: (_row(A, CARLA).locator("form[action$='/activo'] button").click(),
                        A.wait_for_load_state("networkidle"), expect_flash(A, "desactivado"))[2], A)

        def blocked():
            env.go(C, "/login")
            fill(C, {"email": CARLA, "password": temp["carla"]})
            C.click("form button.btn-primary")
            C.wait_for_load_state()
            return expect_flash(C, "incorrectos") + " (cuenta desactivada: no puede entrar)"
        u.step("Carla intenta entrar estando desactivada", "No puede entrar.", blocked, C)
        u.step("Volver a activar a Carla", "Usuario activado.",
               lambda: (_row(A, CARLA).locator("form[action$='/activo'] button").click(),
                        A.wait_for_load_state("networkidle"), expect_flash(A, "activado"))[2], A)
        u.step("Generar una contraseña temporal nueva para Carla", "Muestra la nueva contraseña temporal.",
               lambda: (_row(A, CARLA).locator("form[action$='/reset-password'] button").click(),
                        A.wait_for_load_state("networkidle"), temp.__setitem__("carla", _temp_password(A)),
                        expect_flash(A, "Contraseña temporal"))[3].split(":")[0] + "»", A)
        u.step("Restablecer el 2FA de Carla", "2FA restablecido: lo configurará en su próximo acceso.",
               lambda: (_row(A, CARLA).locator("form[action$='/reset-2fa'] button").click(),
                        A.wait_for_load_state("networkidle"), expect_flash(A, "2FA restablecido"))[2], A)
        u.step("Eliminar a Carla (no tiene facturas)", "Usuaria eliminada con sus datos.",
               lambda: (_row(A, CARLA).locator("form[action$='/eliminar'] button").click(),
                        A.wait_for_load_state("networkidle"), expect_flash(A, "eliminado"),
                        A.locator(f"tbody tr:has-text('{CARLA}')").count() == 0 or
                        (_ for _ in ()).throw(CheckFailed("Carla sigue en la lista")))[2], A)
        u.step("Consultar la auditoría", "Registro de altas, cambios de rol, bloqueos y bajas con fecha y usuario.",
               lambda: (env.go(A, "/admin/auditoria"), see(A, "user_created", "user_deleted"))[1], A)

    # ------------------------------------------------------------------ UAT-28
    with u.scenario("UAT-28", "Primer acceso de un usuario nuevo", "Acceso y seguridad",
                    "Comprobar que un usuario creado por la administradora entra con su contraseña temporal, activa el "
                    "2FA, guarda los códigos y está obligado a cambiar la contraseña antes de usar la app.",
                    "Bruno Martín", ["UAT-27: Bruno creado con contraseña temporal."],
                    ["Contraseña temporal (de la administradora)", f"Contraseña nueva: {PASSWORDS[BRUNO]}"],
                    [("Inicio", "Entrar con contraseña temporal"), ("Entrar con contraseña temporal", "Configurar 2FA"),
                     ("Configurar 2FA", "Guardar códigos"), ("Guardar códigos", "Cambiar contraseña obligatoria"),
                     ("Cambiar contraseña obligatoria", "¿Válida?"), ("¿Válida?", "Errores", "No"),
                     ("Errores", "Cambiar contraseña obligatoria"), ("¿Válida?", "Inicio de la app", "Sí"),
                     ("Inicio de la app", "Fin")]):
        def first_login():
            env.go(B, "/login")
            fill(B, {"email": BRUNO, "password": temp["bruno"]})
            B.click("form button.btn-primary")
            B.wait_for_load_state()
            if "/2fa/configurar" not in B.url:
                raise CheckFailed(f"No pide el 2FA ({B.url})")
            return see(B, "código")
        u.step("Entrar con la contraseña temporal", "Pide configurar el doble factor.", first_login, B)

        def setup2fa():
            B.locator("details summary").first.click()
            secret = B.locator("details code").first.text_content().strip().replace(" ", "")
            B.fill("input[name=code]", pyotp.TOTP(secret).now())
            B.click("form button.btn-primary")
            B.wait_for_load_state()
            return see(B, "códigos")
        u.step("Activar el 2FA con la app de autenticación", "Muestra los códigos de recuperación.", setup2fa, B)

        def ack():
            B.check("#ack")
            B.click("form button.btn-primary")
            B.wait_for_load_state("networkidle")
            if "/cambiar-password" not in B.url:
                raise CheckFailed(f"No obliga a cambiar la contraseña ({B.url})")
            return "Redirige a «Cambiar contraseña» antes de usar la app"
        u.step("Confirmar los códigos", "La app obliga a cambiar la contraseña temporal.", ack, B)
        u.step("Intentar ir a Facturas sin cambiarla", "Vuelve a la pantalla de cambio de contraseña.",
               lambda: (env.go(B, "/facturas/"), "/cambiar-password" in B.url or
                        (_ for _ in ()).throw(CheckFailed(B.url)), "Bloqueado hasta cambiar la contraseña")[2], B)

        def change(current, new, new2, expect):
            def f():
                env.go(B, "/cambiar-password")
                fill(B, {"current": current, "password": new, "password2": new2})
                B.click("main form button.btn-primary")
                B.wait_for_load_state("networkidle")
                return expect_flash(B, expect)
            return f
        u.step("Poner mal la contraseña actual", "Aviso: la contraseña actual no es correcta.",
               change("no-es-esta-123", PASSWORDS[BRUNO], PASSWORDS[BRUNO], "actual no es correcta"), B)
        u.step("Poner una contraseña nueva débil y que no coincide", "Avisos de robustez y de que no coinciden.",
               lambda: change(temp["bruno"], "aaaaaaaaaaaa", "bbbbbbbbbbbb", "no coinciden")(), B)
        u.step("Cambiarla correctamente", "Contraseña actualizada y entra en la app.",
               lambda: change(temp["bruno"], PASSWORDS[BRUNO], PASSWORDS[BRUNO], "Contraseña actualizada")(), B)
        u.step("Cerrar sesión y entrar con la contraseña nueva y el 2FA", "Entra en el inicio.",
               lambda: (B.locator("form[action$='/logout'] button").first.click(), B.wait_for_load_state(),
                        env.login(B, BRUNO), see(B, "Bruno"))[3], B)

    # ------------------------------------------------------------------ UAT-29
    with u.scenario("UAT-29", "Perfil de empresa (SL) y trámites de la sociedad", "Perfil fiscal",
                    "Comprobar que una sociedad limitada ve sus obligaciones (IVA, Impuesto sobre Sociedades, pagos "
                    "fraccionados, retenciones, cuentas anuales y libros) y los trámites con su enlace oficial.",
                    "Bruno Martín (administrador de Tecnologías Bruno SL)", ["UAT-28 superado."],
                    ["Tecnologías Bruno SL · B87654323", "Constituida el 15/01/2024 · desarrollo de software (IAE 845)",
                     "Cifra de negocios 2025: 180.000 € · activo 90.000 € · 2 trabajadores"],
                    [("Inicio", "Mi perfil: Empresa"), ("Mi perfil: Empresa", "Forma jurídica y tamaño"),
                     ("Forma jurídica y tamaño", "Obligaciones de la sociedad"),
                     ("Obligaciones de la sociedad", "Datos fiscales en Ajustes"),
                     ("Datos fiscales en Ajustes", "Trámites de la empresa"), ("Trámites de la empresa", "Fin")]):
        def company():
            env.go(B, "/mi-perfil/")
            fill(B, {"situacion": "empresa"})
            B.wait_for_timeout(300)
            # El perfil tiene otro bloque con estos dos campos (comunidades de bienes), oculto en este caso
            fill(B, {"forma_juridica": "sl", "fecha_constitucion": "2024-01-15"}, "[data-show='empresa']")
            fill(B, {"actividad": "Desarrollo de software", "epigrafe_iae": "845", "comunidad_autonoma": "MD",
                     "cifra_negocios_anterior": "180000", "activo_total": "90000", "plantilla_media": "2"})
            B.locator("main form button.btn-primary").first.click()
            B.wait_for_load_state("networkidle")
            return expect_flash(B, "guardad")
        u.step("Elegir «Empresa» y completar la sociedad", "Perfil guardado.", company, B)
        u.step("Revisar las obligaciones de la sociedad", "303, 390, 200, 202, 347 y las cuentas anuales.",
               lambda: see(B, "303", "200", "202", "Registro Mercantil"), B, focus="#obligaciones")

        def fiscal():
            env.go(B, "/ajustes/?tab=perfil")
            sc = "form[action$='/ajustes/perfil']"
            fill(B, {"nif": "B87654321", "nombre_fiscal": "Tecnologías Bruno SL"}, sc)
            B.locator(f"{sc} button.btn-primary").click()
            B.wait_for_load_state("networkidle")
            bad = expect_flash(B, "NIF")
            fill(B, {"nif": "B87654323", "nombre_fiscal": "Tecnologías Bruno SL", "direccion": "Calle Serrano 50",
                     "codigo_postal": "28001", "municipio": "Madrid", "provincia": "Madrid",
                     "iban": "ES7921000813610123456789"}, sc)
            B.locator(f"{sc} button.btn-primary").click()
            B.wait_for_load_state("networkidle")
            return "NIF B87654321 rechazado (" + bad[:60] + "…) · " + expect_flash(B, "guardad")
        u.step("Datos fiscales de la sociedad (con un NIF mal escrito primero)",
               "Rechaza el NIF con el dígito de control mal; guarda el correcto.", fiscal, B)
        u.step("Abrir los trámites de la empresa", "FNMT de representante, DEHú, Registro Mercantil y modelos.",
               lambda: (env.go(B, "/seguridad-social/tramites"), see(B, "Registro Mercantil"),
                        B.locator("a[href*='certificado-de-representante']").count() or
                        (_ for _ in ()).throw(CheckFailed("Falta la FNMT de representante")),
                        B.locator("a[href*='dehu']").count() or (_ for _ in ()).throw(CheckFailed("Falta la DEHú")),
                        "Enlaces: FNMT representante, DEHú, Registro Mercantil")[4], B)

    # ------------------------------------------------------------------ UAT-30
    with u.scenario("UAT-30", "Facturación de la empresa", "Facturación",
                    "Comprobar clientes y proveedores con NIF de entidad validado, facturas emitidas y recibidas "
                    "(inversión, alquiler con retención, profesional con retención) y cobro.",
                    "Bruno Martín", ["UAT-29 superado."],
                    ["Cliente Uno SL · B28600005", "Proveedor Hardware SL · B85555555",
                     "Patrimonial Centro SA · A28015865 (arrendador)", "Laura Asesora · 00000000T (profesional)",
                     "Ventas: 10.000 € (marzo) y 8.000 € (noviembre)", "Servidor 2.400 € (inversión) · alquiler "
                     "1.000 €/mes − 19 % · asesoría 500 € − 15 %"],
                    [("Inicio", "Contactos"), ("Contactos", "¿NIF válido?"), ("¿NIF válido?", "Corregir", "No"),
                     ("Corregir", "Contactos"), ("¿NIF válido?", "Facturas emitidas", "Sí"),
                     ("Facturas emitidas", "Facturas recibidas"), ("Facturas recibidas", "Cobro"), ("Cobro", "Fin")]):
        ids = {}

        def contact(data, key, expect="guardad"):
            def f():
                env.go(B, "/contactos/nuevo")
                fill(B, data)
                B.locator("main form button.btn-primary").first.click()
                B.wait_for_load_state("networkidle")
                r = expect_flash(B, expect)
                if key:
                    from app.models import Contact

                    ids[key] = env.q(lambda db: Contact.query.filter_by(name=data["name"]).order_by(
                        Contact.id.desc()).first().id)
                return r
            return f
        u.step("Intentar dar de alta un cliente con NIF de entidad erróneo (B28600000)", "Aviso de NIF no válido.",
               contact({"kind": "cliente", "name": "Cliente Uno SL", "nif": "B28600000"}, None, "NIF"), B)
        u.step("Alta del cliente con el NIF correcto", "Cliente guardado.",
               contact({"kind": "cliente", "name": "Cliente Uno SL", "nif": "B28600005", "address": "Gran Vía 1",
                        "postal_code": "28013", "city": "Madrid", "province": "Madrid"}, "cli"), B)
        u.step("Alta del proveedor de hardware", "Proveedor guardado.",
               contact({"kind": "proveedor", "name": "Proveedor Hardware SL", "nif": "B85555555",
                        "address": "Calle Industria 4", "postal_code": "28850", "city": "Torrejón",
                        "province": "Madrid"}, "hw"), B)
        u.step("Alta del arrendador de la oficina con la referencia catastral", "Arrendador guardado.",
               contact({"kind": "proveedor", "name": "Patrimonial Centro SA", "nif": "A28015865",
                        "address": "Calle Velázquez 20", "postal_code": "28001", "city": "Madrid",
                        "province": "Madrid", "catastral_ref": "1234567VK4713S0002BC",
                        "property_address": "Calle Serrano 50, oficina 3", "property_city": "Madrid",
                        "property_postal_code": "28001"}, "landlord"), B)
        u.step("Alta de la asesora (persona física)", "Proveedora guardada.",
               contact({"kind": "proveedor", "name": "Laura Asesora", "nif": "00000000T",
                        "address": "Calle Goya 7", "postal_code": "28001", "city": "Madrid",
                        "province": "Madrid"}, "advisor"), B)

        def issue(key, desc, price, date):
            def f():
                env.go(B, "/facturas/nueva/emitida")
                fill(B, {"contact_id": str(ids[key]), "issue_date": date, "irpf_rate": "0"})
                B.locator("[name='line_desc']").first.fill(desc)
                B.locator("[name='line_qty']").first.fill("1")
                B.locator("[name='line_price']").first.fill(str(price))
                B.locator("button[value='issue']").click()
                B.wait_for_load_state("networkidle")
                return expect_flash(B, "emitid")
            return f
        u.step("Emitir la factura de marzo (10.000 €)", "Factura emitida.",
               issue("cli", "Desarrollo de aplicación (hito 1)", 10000, f"{YEAR}-03-15"), B)
        ids["inv1"] = int(re.search(r"/facturas/(\d+)", B.url).group(1))
        u.step("Marcarla como cobrada", "Factura cobrada (el cobro se contabiliza en el banco).",
               lambda: (B.locator("form[action$='/pagada'] button").first.click(), B.wait_for_load_state(),
                        expect_flash(B, "cobrad"))[2], B)
        u.step("Emitir la factura de noviembre (8.000 €)", "Factura emitida.",
               issue("cli", "Desarrollo de aplicación (hito 2)", 8000, f"{YEAR}-11-20"), B)

        def received(key, number, date, desc, price, category, irpf="0", extra=None):
            def f():
                env.go(B, "/facturas/nueva/recibida")
                fill(B, {"contact_id": str(ids[key]), "number": number, "issue_date": date, "category": category,
                         "irpf_rate": irpf})
                fill(B, extra or {})
                B.locator("[name='line_desc']").first.fill(desc)
                B.locator("[name='line_qty']").first.fill("1")
                B.locator("[name='line_price']").first.fill(str(price))
                B.locator("main button[type=submit]:has-text('Guardar gasto')").click()
                B.wait_for_load_state("networkidle")
                return expect_flash(B, "guardad")
            return f
        u.step("Registrar el servidor como bien de inversión (2.400 €)", "Gasto guardado como inmovilizado.",
               received("hw", "HW-2026-77", f"{YEAR}-02-10", "Servidor Dell PowerEdge", 2400, "inversion",
                        extra={"is_investment_good": True}), B)
        u.step("Registrar el alquiler de la oficina de diciembre con retención del 19 %", "Gasto guardado.",
               received("landlord", "ALQ-12", f"{YEAR}-12-01", "Alquiler oficina diciembre", 1000, "alquiler", "19"), B)
        u.step("Registrar la asesoría con retención del 15 %", "Gasto guardado.",
               received("advisor", "LA-45", f"{YEAR}-10-31", "Asesoría contable y fiscal", 500,
                        "servicios_profesionales", "15"), B)

    # ------------------------------------------------------------------ UAT-31
    with u.scenario("UAT-31", "Contabilidad: inicio y asientos automáticos", "Contabilidad",
                    "Comprobar que las facturas, cobros y pagos generan solos sus asientos del PGC de pymes y que no "
                    "se pueden editar a mano (se cambian desde su origen).",
                    "Bruno Martín", ["Facturas de UAT-30."], ["Ejercicio 2026"],
                    [("Inicio", "Factura / cobro / modelo"), ("Factura / cobro / modelo", "Asiento automático"),
                     ("Asiento automático", "Libro diario"), ("Libro diario", "¿Editar?"),
                     ("¿Editar?", "Se cambia en su origen", "Sí"), ("¿Editar?", "Fin", "No"),
                     ("Se cambia en su origen", "Fin")]):
        u.step("Abrir Contabilidad", "Resumen del año: resultado, banco, clientes, Hacienda y accesos.",
               lambda: (env.go(B, f"/contabilidad/?ejercicio={YEAR}"), see(B, "Contabilidad"))[1], B)
        u.step("Poner al día los asientos automáticos", "Mensaje con los asientos creados.",
               lambda: (B.locator("form[action*='/sincronizar'] button").first.click(), B.wait_for_load_state(),
                        expect_flash(B, "Asientos automáticos al día"))[2], B)
        u.step("Ver el libro diario", "Asientos de las facturas: cliente 430 a 705 y 477; inversión 217 y 472 a "
               "proveedor de inmovilizado 523; servicios 623 con retención 4751.",
               lambda: (env.go(B, f"/contabilidad/asientos?ejercicio={YEAR}"),
                        see(B, "705", "430", "477", "472", "217", "523", "4751"))[1], B)
        u.step("Filtrar el diario por la cuenta 705 (prestaciones de servicios)", "Solo los asientos de ventas.",
               lambda: (env.go(B, f"/contabilidad/asientos?ejercicio={YEAR}&cuenta=705"),
                        see(B, "Cliente Uno", absent=("Laura Asesora",)))[1], B)

        def edit_auto():
            from app.models import JournalEntry, User

            uid = env.user_id(BRUNO)
            eid = env.q(lambda db: JournalEntry.query.filter(JournalEntry.user_id == uid,
                                                             JournalEntry.source.isnot(None),
                                                             JournalEntry.kind != "manual").first().id)
            env.go(B, f"/contabilidad/asientos/{eid}/editar")
            return expect_flash(B, "desde su origen")
        u.step("Intentar editar un asiento automático", "Aviso: se cambia desde la factura, el cobro o el modelo.",
               edit_auto, B)

    # ------------------------------------------------------------------ UAT-32
    with u.scenario("UAT-32", "Asientos con plantilla y asientos libres", "Contabilidad",
                    "Comprobar los asientos «para niños» con plantilla (capital, nómina, comisión) y el asiento libre "
                    "de Debe y Haber con control de cuadre, edición y borrado.",
                    "Bruno Martín", ["Contabilidad activa (UAT-31)."],
                    ["Capital: 3.000 €", "Nómina: bruto 2.000 €, IRPF 300 €, SS trabajador 130 €, SS empresa 640 €",
                     "Comisión bancaria 15 €", "Asiento libre: 629 a 572 por 100 € (primero descuadrado 100/90)"],
                    [("Inicio", "Nuevo asiento"), ("Nuevo asiento", "¿Plantilla o libre?"),
                     ("¿Plantilla o libre?", "Elegir tarjeta e importes", "Plantilla"),
                     ("¿Plantilla o libre?", "Debe y Haber", "Libre"), ("Debe y Haber", "¿Cuadra?"),
                     ("¿Cuadra?", "Aviso de descuadre", "No"), ("Aviso de descuadre", "Debe y Haber"),
                     ("¿Cuadra?", "Asiento guardado", "Sí"), ("Elegir tarjeta e importes", "Asiento guardado"),
                     ("Asiento guardado", "Editar / borrar"), ("Editar / borrar", "Fin")]):
        def tpl(key, values):
            def f():
                env.go(B, f"/contabilidad/asientos/nuevo?ejercicio={YEAR}")
                B.locator(f"button.tpl-open[data-target='tpl-{key}']").click()
                form = B.locator(f"#tpl-{key}")
                form.locator("[name='date']").fill(f"{YEAR}-06-30")
                for k, v in values.items():
                    form.locator(f"[name='{k}']").fill(v)
                form.locator("button").click()
                B.wait_for_load_state("networkidle")
                return expect_flash(B, "Asiento guardado")
            return f
        u.step("Plantilla «Los socios ponen el capital» (3.000 €)", "Asiento 572 a 100.",
               tpl("aportacion_capital", {"importe": "3000"}), B)
        u.step("Plantilla «Nómina de un trabajador»", "Asiento 640/642 a 4751/476/465.",
               tpl("nomina", {"bruto": "2000", "irpf": "300", "ss_trabajador": "130", "ss_empresa": "640"}), B)
        u.step("Plantilla «El banco me cobra una comisión» (15 €)", "Asiento 626 a 572.",
               tpl("comision_bancaria", {"importe": "15"}), B)

        def free(debit, credit, expect):
            def f():
                env.go(B, f"/contabilidad/asientos/nuevo?ejercicio={YEAR}")
                B.click("button[data-bs-target='#freePane']")
                fm = B.locator("#entryForm")
                fm.locator("[name='date']").fill(f"{YEAR}-07-15")
                fm.locator("[name='concept']").fill("Reparación del aire acondicionado")
                fm.locator("[name='document_ref']").fill("REP-88")
                acc = fm.locator("[name='line_account']")
                acc.nth(0).fill("622")
                fm.locator("[name='line_debit']").nth(0).fill(debit)
                acc.nth(1).fill("572")
                fm.locator("[name='line_credit']").nth(1).fill(credit)
                fm.locator("button.btn-primary").click()
                B.wait_for_load_state("networkidle")
                return expect_flash(B, expect)
            return f
        u.step("Asiento libre descuadrado (Debe 100, Haber 90)", "Aviso: el asiento no cuadra; no se guarda.",
               free("100", "90", "no cuadra"), B)
        u.step("Asiento libre cuadrado (622 a 572 por 100 €)", "Asiento guardado.", free("100", "100",
                                                                                     "Asiento guardado"), B)

        def edit_free():
            from app.models import JournalEntry

            eid = env.q(lambda db: JournalEntry.query.filter_by(document_ref="REP-88").first().id)
            env.ids["free_entry"] = eid
            env.go(B, f"/contabilidad/asientos/{eid}/editar")
            B.locator("#entryForm [name='concept']").fill("Reparación del aire acondicionado (oficina)")
            B.locator("#entryForm button.btn-primary").click()
            B.wait_for_load_state("networkidle")
            return expect_flash(B, "Asiento actualizado")
        u.step("Editar el asiento libre", "Asiento actualizado.", edit_free, B)
        u.step("Borrar el asiento libre", "Asiento eliminado.",
               lambda: (env.go(B, f"/contabilidad/asientos?ejercicio={YEAR}&q=REP-88"),
                        B.locator(f"form[action$='/asientos/{env.ids['free_entry']}/eliminar'] button").click(),
                        B.wait_for_load_state("networkidle"), expect_flash(B, "Asiento eliminado"))[3], B)

    # ------------------------------------------------------------------ UAT-33
    with u.scenario("UAT-33", "Plan de cuentas y subcuentas", "Contabilidad",
                    "Comprobar la búsqueda en el PGC de pymes, la creación y el borrado de subcuentas propias y el "
                    "rechazo de códigos que no pertenecen al plan.",
                    "Bruno Martín", ["Contabilidad activa."], ["Subcuenta 5720001 «Banco Sabadell»", "Código erróneo 999"],
                    [("Inicio", "Plan de cuentas"), ("Plan de cuentas", "Buscar"), ("Buscar", "Crear subcuenta"),
                     ("Crear subcuenta", "¿Código válido?"), ("¿Código válido?", "Aviso", "No"),
                     ("¿Código válido?", "Subcuenta guardada", "Sí"), ("Subcuenta guardada", "Borrar si no tiene apuntes"),
                     ("Borrar si no tiene apuntes", "Fin")]):
        u.step("Buscar «banco» en el plan", "Aparecen 572 y 626.",
               lambda: (env.go(B, "/contabilidad/plan?q=banco"), see(B, "572", "Bancos"))[1], B)

        def sub(code, name, expect):
            def f():
                env.go(B, "/contabilidad/plan")
                fm = B.locator("form:has([name='name'][placeholder='Banco Sabadell'])")
                fm.locator("[name='code']").fill(code)
                fm.locator("[name='name']").fill(name)
                fm.locator("button").click()
                B.wait_for_load_state("networkidle")
                return expect_flash(B, expect)
            return f
        u.step("Crear una subcuenta con código que no es del plan (999)", "Aviso: no empieza por una cuenta del PGC.",
               sub("9990001", "Inventada", "PGC"), B)
        u.step("Crear la subcuenta 5720001 «Banco Sabadell»", "Subcuenta guardada.",
               sub("5720001", "Banco Sabadell", "Subcuenta guardada"), B)
        u.step("Borrar la subcuenta (no tiene apuntes)", "Subcuenta borrada.",
               lambda: (env.go(B, "/contabilidad/plan?q=5720001"),
                        B.locator("form:has(input[name='action'][value='delete']) button").first.click(),
                        B.wait_for_load_state("networkidle"), expect_flash(B, "Subcuenta borrada"))[3], B)

    # ------------------------------------------------------------------ UAT-34
    with u.scenario("UAT-34", "Libros contables y exportaciones", "Contabilidad",
                    "Comprobar el libro mayor, el balance de sumas y saldos por niveles, el balance de situación y la "
                    "cuenta de pérdidas y ganancias (con casillas del 200), y su descarga en Excel, CSV y PDF.",
                    "Bruno Martín", ["Asientos de UAT-31 y UAT-32."], ["Ejercicio 2026"],
                    [("Inicio", "Diario"), ("Diario", "Mayor"), ("Mayor", "Sumas y saldos"), ("Sumas y saldos", "Balance"),
                     ("Balance", "Pérdidas y ganancias"), ("Pérdidas y ganancias", "Exportar Excel / CSV / PDF"),
                     ("Exportar Excel / CSV / PDF", "Fin")]):
        u.step("Abrir el mayor del banco (572)", "Movimientos con saldo acumulado.",
               lambda: (env.go(B, f"/contabilidad/mayor?ejercicio={YEAR}&cuenta=572"), see(B, "572", "Saldo"))[1], B)
        u.step("Balance de sumas y saldos (detalle)", "Debe, Haber y saldo por cuenta; sumas iguales.",
               lambda: (env.go(B, f"/contabilidad/sumas-y-saldos?ejercicio={YEAR}"), see(B, "Sumas"))[1], B)
        u.step("Sumas y saldos por grupos (nivel 1)", "Totales por grupo del PGC.",
               lambda: (env.go(B, f"/contabilidad/sumas-y-saldos?ejercicio={YEAR}&nivel=1"), see(B, "Sumas"))[1], B)
        u.step("Sumas y saldos por subgrupos y cuentas (niveles 2 y 3)", "Totales agregados.",
               lambda: (env.go(B, f"/contabilidad/sumas-y-saldos?ejercicio={YEAR}&nivel=2"),
                        env.go(B, f"/contabilidad/sumas-y-saldos?ejercicio={YEAR}&nivel=3"), see(B, "Sumas"))[2], B)
        u.step("Balance de situación", "Activo = Patrimonio neto + Pasivo.",
               lambda: (env.go(B, f"/contabilidad/balance?ejercicio={YEAR}"), see(B, "Activo", "Patrimonio neto"))[1], B)
        u.step("Cuenta de pérdidas y ganancias", "Ingresos, gastos y resultado con las casillas del modelo 200.",
               lambda: (env.go(B, f"/contabilidad/perdidas-y-ganancias?ejercicio={YEAR}"),
                        see(B, "Importe neto de la cifra de negocios"))[1], B)
        u.step("Exportar los libros", "Diario (Excel), mayor (PDF), sumas (CSV), balance (PDF) y PyG (Excel).",
               lambda: " · ".join([
                   _export(env, u, B, f"/contabilidad/exportar/diario.xlsx?ejercicio={YEAR}", "xlsx"),
                   _export(env, u, B, f"/contabilidad/exportar/mayor.pdf?ejercicio={YEAR}&cuenta=572", "pdf"),
                   _export(env, u, B, f"/contabilidad/exportar/sumas.csv?ejercicio={YEAR}", "csv"),
                   _export(env, u, B, f"/contabilidad/exportar/balance.pdf?ejercicio={YEAR}", "pdf"),
                   _export(env, u, B, f"/contabilidad/exportar/pyg.xlsx?ejercicio={YEAR}", "xlsx")]), B)

    # ------------------------------------------------------------------ UAT-35
    with u.scenario("UAT-35", "Cuadre de la contabilidad con la AEAT", "Contabilidad",
                    "Comprobar que la app compara la contabilidad con los modelos (IVA con el 303, retenciones con el "
                    "111/115/123 y resultado con el 200) y muestra verde, amarillo o rojo.",
                    "Bruno Martín", ["Contabilidad y facturas del año."], ["Ejercicio 2026"],
                    [("Inicio", "¿Cuadra todo?"), ("¿Cuadra todo?", "¿Debe = Haber?"),
                     ("¿Debe = Haber?", "IVA contable = 303"), ("IVA contable = 303", "Retenciones = 111/115"),
                     ("Retenciones = 111/115", "Resultado = 200"), ("Resultado = 200", "Fin")]):
        def rec():
            env.go(B, f"/contabilidad/cuadre?ejercicio={YEAR}")
            ok = B.locator(".bi-check-circle-fill").count()
            err = B.locator(".bi-x-circle-fill").count()
            warn = B.locator(".bi-exclamation-circle-fill").count()
            if err:
                raise CheckFailed(f"Hay {err} comprobaciones en rojo")
            return f"{ok} comprobaciones en verde, {warn} en amarillo (a revisar), 0 en rojo"
        u.step("Abrir «¿Cuadra todo?»", "Sin errores en rojo; el Debe y el Haber cuadran.", rec, B)

    # ------------------------------------------------------------------ UAT-36
    with u.scenario("UAT-36", "Cierre del ejercicio: IVA, amortización, Impuesto sobre Sociedades", "Contabilidad",
                    "Comprobar la liquidación del IVA de cada trimestre, la amortización según tablas, el asiento del "
                    "Impuesto sobre Sociedades, el cierre (regularización, cierre y apertura), el bloqueo del año "
                    "cerrado y la reapertura.",
                    "Bruno Martín", ["Contabilidad del año completa."], ["Ejercicio 2026"],
                    [("Inicio", "Liquidar IVA 1T-4T"), ("Liquidar IVA 1T-4T", "Amortizar bienes"),
                     ("Amortizar bienes", "Contabilizar el Impuesto sobre Sociedades"),
                     ("Contabilizar el Impuesto sobre Sociedades", "Cerrar el ejercicio"),
                     ("Cerrar el ejercicio", "Año bloqueado"), ("Año bloqueado", "¿Hay que cambiar algo?"),
                     ("¿Hay que cambiar algo?", "Reabrir", "Sí"), ("Reabrir", "Liquidar IVA 1T-4T"),
                     ("¿Hay que cambiar algo?", "Fin", "No")]):
        def vat(q):
            def f():
                env.go(B, f"/contabilidad/cierre?ejercicio={YEAR}")
                B.locator(f"form:has(input[name='trimestre'][value='{q}']) button").click()
                B.wait_for_load_state("networkidle")
                return expect_flash(B, "trimestre")
            return f
        for q in (1, 2, 3, 4):
            u.step(f"Liquidar el IVA del {q}.º trimestre", "IVA liquidado (o sin IVA que liquidar).", vat(q), B,
                   focus="#iva")
        u.step("Contabilizar la amortización del servidor", "Amortización contabilizada (tabla oficial, por días).",
               lambda: (env.go(B, f"/contabilidad/cierre?ejercicio={YEAR}"),
                        B.locator("form:has(input[name='action'][value='amortizacion']) button").click(),
                        B.wait_for_load_state("networkidle"), expect_flash(B, "Amortización contabilizada"))[3], B,
               focus="#amortizacion")
        u.step("Contabilizar el Impuesto sobre Sociedades", "Gasto 6300 y cuota a pagar 4752.",
               lambda: (env.go(B, f"/contabilidad/cierre?ejercicio={YEAR}"),
                        B.locator("form:has(input[name='action'][value='impuesto']) button").click(),
                        B.wait_for_load_state("networkidle"), expect_flash(B, "Impuesto sobre Sociedades"))[3], B,
               focus="#impuesto")
        u.step("Cerrar el ejercicio", "Regularización, cierre y apertura del año siguiente.",
               lambda: (B.locator("form:has(input[name='action'][value='cerrar']) button").click(),
                        B.wait_for_load_state("networkidle"), expect_flash(B, "cerrado"))[2], B, focus="#cierre")

        def blocked():
            env.go(B, f"/contabilidad/asientos/nuevo?ejercicio={YEAR}")
            B.locator("button.tpl-open[data-target='tpl-comision_bancaria']").click()
            fm = B.locator("#tpl-comision_bancaria")
            fm.locator("[name='date']").fill(f"{YEAR}-12-20")
            fm.locator("[name='importe']").fill("5")
            fm.locator("button").click()
            B.wait_for_load_state("networkidle")
            return expect_flash(B, "está cerrado")
        u.step("Intentar apuntar algo en el año cerrado", "Aviso: el ejercicio está cerrado.", blocked, B)
        u.step("Ver el diario con la apertura del año siguiente", "Asiento de apertura a 1 de enero.",
               lambda: (env.go(B, f"/contabilidad/asientos?ejercicio={YEAR + 1}"), see(B, "pertura"))[1], B)
        u.step("Reabrir el ejercicio", "Se quitan regularización, cierre y apertura.",
               lambda: (env.go(B, f"/contabilidad/cierre?ejercicio={YEAR}"),
                        B.locator("form:has(input[name='action'][value='reabrir']) button").click(),
                        B.wait_for_load_state("networkidle"), expect_flash(B, "reabierto"))[3], B, focus="#cierre")

        def green():
            env.go(B, f"/contabilidad/cuadre?ejercicio={YEAR}")
            bad = B.locator(".bi-x-circle-fill, .bi-exclamation-circle-fill").count()
            ok = B.locator(".bi-check-circle-fill").count()
            if bad:
                titles = B.locator(".list-group-item:has(.bi-exclamation-circle-fill, .bi-x-circle-fill) .fw-semibold")
                raise CheckFailed("Pendiente: " + "; ".join(titles.all_inner_texts()))
            return f"Todo en verde: {ok} comprobaciones"
        u.step("Volver a «¿Cuadra todo?» tras liquidar el IVA y amortizar", "Todas las comprobaciones en verde.",
               green, B)

    # ------------------------------------------------------------------ UAT-37
    with u.scenario("UAT-37", "Modelos de la sociedad: 200, 202, 123, 193 y 232", "Modelos AEAT",
                    "Comprobar el Impuesto sobre Sociedades desde la contabilidad (o solo desde facturas), los pagos "
                    "fraccionados en sus dos modalidades, las retenciones del capital mobiliario y la informativa de "
                    "operaciones vinculadas.", "Bruno Martín", ["Contabilidad del año (UAT-31 a UAT-36)."],
                    ["Microempresa (cifra < 1 M€): 21 % / 22 %", "202 periodo 3P", "123 4T: dividendo 5.000 € a 1 socio",
                     "232: sin operaciones vinculadas por encima de los umbrales"],
                    [("Inicio", "Modelo 200"), ("Modelo 200", "¿Fuente?"),
                     ("¿Fuente?", "Pérdidas y ganancias", "Contabilidad"), ("¿Fuente?", "Facturas", "Solo facturas"),
                     ("Pérdidas y ganancias", "202 cuota o base"), ("Facturas", "202 cuota o base"),
                     ("202 cuota o base", "123 y 193"), ("123 y 193", "232"), ("232", "Fin")]):
        def model(code, period, *texts):
            def f():
                env.go(B, f"/modelos/{code}?ejercicio={YEAR}&periodo={period}")
                return see(B, f"Modelo {code}", *texts)
            return f
        u.step("Abrir el modelo 200 con la contabilidad como fuente", "Parte del resultado contable (PyG).",
               model("200", "0A", "contabilidad"), B)
        u.step("Cambiar la fuente a «Solo facturas»", "Recalcula con facturas y datos adicionales.",
               lambda: (B.locator("#inputsForm [name='inp_fuente']").select_option("facturas"),
                        B.locator("#inputsForm button:has-text('Recalcular')").click(), B.wait_for_load_state(),
                        see(B, "Modelo 200"))[3], B, focus="#inputsForm")
        u.step("Volver a la contabilidad y descargar el resumen PDF", "PDF del borrador.",
               lambda: (B.locator("#inputsForm [name='inp_fuente']").select_option(""),
                        B.locator("#inputsForm button:has-text('Recalcular')").click(), B.wait_for_load_state(),
                        _export(env, u, B, f"/modelos/200/exportar.pdf?ejercicio={YEAR}&periodo=0A", "pdf"))[3], B)
        u.step("Abrir el 202 del 3P en modalidad de cuota", "Sin 200 anterior: base 0 y aviso.",
               model("202", "3P", "Modalidad"), B)
        u.step("Cambiar a modalidad de base", "Calcula sobre la base del año con la escala de 5/7.",
               lambda: (B.locator("#inputsForm [name='inp_modalidad']").select_option("base"),
                        B.locator("#inputsForm button:has-text('Recalcular')").click(), B.wait_for_load_state(),
                        see(B, "Base del pago fraccionado"))[3], B, focus="text=Casillas del borrador")
        u.step("Descargar el fichero del 202", "Fichero BOE.",
               lambda: _export(env, u, B, f"/modelos/202/exportar.boe?ejercicio={YEAR}&periodo=3P&inp_modalidad=base",
                               "boe"), B)
        u.step("Modelo 123 del 4T: dividendo de 5.000 € a un socio", "Retención del 19 %: 950,00 €.",
               lambda: (env.go(B, f"/modelos/123?ejercicio={YEAR}&periodo=4T"),
                        B.locator("#inputsForm [name='inp_dividendos']").fill("5000"),
                        B.locator("#inputsForm [name='inp_perceptores']").fill("1"),
                        B.locator("#inputsForm button:has-text('Recalcular')").click(), B.wait_for_load_state(),
                        B.locator("form[action$='/guardar'] button").first.click(), B.wait_for_load_state(),
                        see(B, "950,00"))[6], B)
        u.step("Modelo 193 anual", "Resume el 4T con 5.000 € y 950,00 € de retención.",
               model("193", "0A", "950,00"), B)
        u.step("Modelo 232 de operaciones vinculadas", "Explica cuándo se presenta; sin operaciones: no se presenta.",
               model("232", "0A", "vinculad"), B)
