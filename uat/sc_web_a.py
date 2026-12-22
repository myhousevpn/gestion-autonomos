"""Escenarios web 1: acceso, perfil, ajustes, contactos, presupuestos, facturas y documentos (autónoma Ana)."""
from __future__ import annotations

import re

from .env import PASSWORDS, YEAR, make_pdf, make_png
from .framework import CheckFailed, expect_flash, fill, see

ANA = "ana@uat.es"


def run(u, env, P):
    A = P["A"]  # navegador de Ana (escritorio)

    # ------------------------------------------------------------------ UAT-01
    with u.scenario("UAT-01", "Instalación y primer acceso del administrador", "Acceso y seguridad",
                    "Comprobar que en una instalación nueva se crea la cuenta de administrador y que el primer acceso "
                    "obliga a activar el doble factor (2FA) y a guardar los códigos de recuperación.",
                    "Ana García (administradora y autónoma)",
                    ["Aplicación recién instalada, base de datos vacía.", "Navegador sin sesión."],
                    ["Nombre: Ana García López", f"E-mail: {ANA}", "Contraseña: (robusta, 16 caracteres)",
                     "App de autenticación: TOTP (Google Authenticator, Authy…)"],
                    [("Inicio", "Abrir la app"), ("Abrir la app", "¿Hay usuarios?"),
                     ("¿Hay usuarios?", "Crear administrador", "No"), ("¿Hay usuarios?", "Iniciar sesión", "Sí"),
                     ("Crear administrador", "Iniciar sesión"), ("Iniciar sesión", "¿2FA configurado?"),
                     ("¿2FA configurado?", "Escanear QR y verificar código", "No"),
                     ("Escanear QR y verificar código", "Guardar códigos de recuperación"),
                     ("Guardar códigos de recuperación", "Inicio de la app"),
                     ("¿2FA configurado?", "Introducir código 2FA", "Sí"), ("Introducir código 2FA", "Inicio de la app"),
                     ("Inicio de la app", "Fin")]):
        u.step("Abrir la aplicación por primera vez", "Redirige al asistente de instalación (crear administrador).",
               lambda: (env.go(A, "/"), "/setup" in A.url or (_ for _ in ()).throw(CheckFailed(A.url)),
                        see(A, "administrador"))[2], A)
        u.step("Probar contraseñas distintas en la confirmación", "La app no deja crear la cuenta y avisa.",
               lambda: (fill(A, {"name": "Ana García López", "email": ANA, "password": PASSWORDS[ANA],
                                 "password2": "otra-distinta-123"}),
                        A.click("form button.btn-primary"), A.wait_for_load_state(), expect_flash(A, "contraseñas"))[3],
               A)
        u.step("Crear la cuenta de administrador con datos correctos",
               "Mensaje «Administrador creado» y pantalla de inicio de sesión.",
               lambda: (fill(A, {"name": "Ana García López", "email": ANA, "password": PASSWORDS[ANA],
                                 "password2": PASSWORDS[ANA]}),
                        A.click("form button.btn-primary"), A.wait_for_load_state(),
                        expect_flash(A, "Administrador creado"))[3], A)

        def login_first():
            fill(A, {"email": ANA, "password": PASSWORDS[ANA]})
            A.click("form button.btn-primary")
            A.wait_for_load_state()
            if "/2fa/configurar" not in A.url:
                raise CheckFailed(f"Se esperaba la configuración de 2FA y se abrió {A.url}")
            return see(A, "código")
        u.step("Iniciar sesión por primera vez", "Pide configurar el doble factor con un código QR.", login_first, A)
        u.step("Introducir un código 2FA incorrecto", "La app rechaza el código.",
               lambda: (A.fill("input[name=code]", "000000"), A.click("form button.btn-primary"),
                        A.wait_for_load_state(), expect_flash(A, "no es correcto"))[3], A)

        def ok2fa():
            import pyotp
            # el secreto pendiente está en la sesión: se lee del texto «clave» que muestra la página
            A.locator("details summary").first.click()
            secret = (A.locator("details code").first.text_content() or "").strip().replace(" ", "")
            if not secret:
                raise CheckFailed("No se muestra la clave para introducirla a mano")
            A.fill("input[name=code]", pyotp.TOTP(secret).now())
            A.click("form button.btn-primary")
            A.wait_for_load_state()
            if "/2fa/codigos" not in A.url:
                raise CheckFailed(f"Tras verificar se abrió {A.url}")
            return see(A, "códigos")
        u.step("Escanear el QR e introducir el código de la app de autenticación",
               "Activa el 2FA y muestra 10 códigos de recuperación.", ok2fa, A)
        u.step("Confirmar que se han guardado los códigos y continuar",
               "Pide aceptar las condiciones de uso y la política de privacidad (solo la primera vez).",
               lambda: (A.check("#ack"), A.click("form button.btn-primary"), A.wait_for_load_state("networkidle"),
                        "/condiciones/aceptar" in A.url or (_ for _ in ()).throw(CheckFailed(A.url)),
                        see(A, "Antes de empezar", "Condiciones de uso", "Política de privacidad"))[4], A)

        def accept_terms():
            A.click("form button.btn-primary")           # sin marcar la casilla no deja pasar
            A.wait_for_load_state("networkidle")
            if "/condiciones/aceptar" not in A.url:
                raise CheckFailed("Ha dejado continuar sin aceptar las condiciones")
            A.check("#accept")
            A.click("form button.btn-primary")
            A.wait_for_load_state("networkidle")
            if "/inicio" not in A.url and "/mi-perfil" not in A.url:
                raise CheckFailed(A.url)
            return f"Condiciones aceptadas; abierta la pantalla {A.url.replace(env.base, '')}"
        u.step("Aceptar las condiciones de uso y la política de privacidad", "Entra en la aplicación (inicio).",
               accept_terms, A)
        u.step("Volver a abrir la instalación", "Ya no se puede crear otro administrador: lleva al inicio.",
               lambda: (env.go(A, "/setup"), "/setup" not in A.url or (_ for _ in ()).throw(CheckFailed(A.url)),
                        f"Redirige a {A.url.replace(env.base, '')}")[2], A)

    # ------------------------------------------------------------------ UAT-02
    L = P["L"]
    with u.scenario("UAT-02", "Inicio y cierre de sesión con doble factor", "Acceso y seguridad",
                    "Comprobar el acceso con contraseña y código 2FA, los mensajes de error y el cierre de sesión.",
                    "Ana García", ["UAT-01 superado: existe la cuenta con 2FA activo."],
                    [f"E-mail: {ANA}", "Contraseña errónea: «Incorrecta-123»", "Código 2FA erróneo: 123456"],
                    [("Inicio", "Portada pública"), ("Portada pública", "Pantalla de acceso"),
                     ("Pantalla de acceso", "¿Contraseña correcta?"),
                     ("¿Contraseña correcta?", "Mensaje de error", "No"), ("Mensaje de error", "Pantalla de acceso"),
                     ("¿Contraseña correcta?", "Pedir código 2FA", "Sí"), ("Pedir código 2FA", "¿Código válido?"),
                     ("¿Código válido?", "Código incorrecto", "No"), ("Código incorrecto", "Pedir código 2FA"),
                     ("¿Código válido?", "Inicio de la app", "Sí"), ("Inicio de la app", "Cerrar sesión"),
                     ("Cerrar sesión", "Fin")]):
        def landing():
            env.go(L, "/")
            if L.locator(".public-header").count() == 0 or "no es un servicio de la AEAT" not in L.inner_text("body"):
                raise CheckFailed("No se ve la portada pública")
            L.locator(".landing-hero a:has-text('Iniciar sesión')").click()
            L.wait_for_load_state()
            if "/login" not in L.url:
                raise CheckFailed(L.url)
            return "Portada con funciones, aviso de que no es un servicio oficial y botón «Iniciar sesión» → /login"
        u.step("Abrir la dirección de la app sin sesión y pulsar «Iniciar sesión»",
               "Se ve la portada pública; el botón lleva a la pantalla de acceso.", landing, L)
        u.step("Abrir una página privada sin sesión (/facturas/)", "Redirige a la pantalla de acceso.",
               lambda: (env.go(L, "/facturas/"), "/login" in L.url or (_ for _ in ()).throw(CheckFailed(L.url)),
                        see(L, "Iniciar sesión") if "Iniciar" in L.inner_text("body") else see(L, "Contraseña"))[2], L)
        u.step("Entrar con contraseña incorrecta", "Mensaje de credenciales incorrectas; no entra.",
               lambda: (fill(L, {"email": ANA, "password": "Incorrecta-123"}), L.click("form button.btn-primary"),
                        L.wait_for_load_state(), expect_flash(L, "incorrect"))[3], L)
        u.step("Entrar con la contraseña correcta", "Pide el código de doble factor.",
               lambda: (fill(L, {"email": ANA, "password": PASSWORDS[ANA]}), L.click("form button.btn-primary"),
                        L.wait_for_load_state(), "/2fa/verificar" in L.url or (_ for _ in ()).throw(
                            CheckFailed(L.url)), see(L, "código"))[4], L)
        u.step("Introducir un código 2FA erróneo", "Mensaje «Código incorrecto».",
               lambda: (L.fill("input[name=code]", "123456"), L.click("form button.btn-primary"),
                        L.wait_for_load_state(), expect_flash(L, "Código incorrecto"))[3], L)
        u.step("Introducir el código 2FA correcto", "Entra en la aplicación.",
               lambda: (L.fill("input[name=code]", env.totp(ANA)), L.click("form button.btn-primary"),
                        L.wait_for_load_state("networkidle"),
                        "/login" not in L.url and "/2fa" not in L.url or (_ for _ in ()).throw(CheckFailed(L.url)),
                        f"Abierta {L.url.replace(env.base, '')}")[4], L)
        u.step("Cerrar sesión desde el menú", "Vuelve a la pantalla de acceso con aviso de sesión cerrada.",
               lambda: (L.locator("form[action$='/logout'] button").first.click(force=True),
                        L.wait_for_load_state(), "/login" in L.url or (_ for _ in ()).throw(CheckFailed(L.url)),
                        f"Abierta {L.url.replace(env.base, '')}")[3], L)
        u.step("Intentar volver atrás a una página privada", "Sin sesión, vuelve a pedir acceso.",
               lambda: (env.go(L, "/inicio"), "/login" in L.url or (_ for _ in ()).throw(CheckFailed(L.url)),
                        "Redirige a /login")[2], L)

    # Cerrar sesión cierra todas las sesiones del usuario (también la del otro navegador): Ana vuelve a entrar.
    env.login(A, ANA)

    # ------------------------------------------------------------------ UAT-03
    with u.scenario("UAT-03", "Perfil fiscal de una autónoma profesional", "Perfil fiscal",
                    "Comprobar que la bio fiscal determina los modelos y obligaciones de una autónoma profesional "
                    "en estimación directa simplificada, con enlaces a la web oficial de cada trámite.",
                    "Ana García", ["Sesión iniciada (UAT-01)."],
                    ["Situación: autónoma persona física", "Actividad: consultoría informática (epígrafe IAE 763)",
                     "Clientes: empresas y profesionales", "IRPF: estimación directa simplificada",
                     "Comunidad: Madrid", "Alta: 01/03/2024", "Cifra de negocios del año anterior: 48.000 €"],
                    [("Inicio", "Mi perfil"), ("Mi perfil", "Elegir situación"),
                     ("Elegir situación", "Describir actividad y clientes"),
                     ("Describir actividad y clientes", "Guardar"), ("Guardar", "Calcular obligaciones"),
                     ("Calcular obligaciones", "Lista de modelos con su plazo y enlace"),
                     ("Lista de modelos con su plazo y enlace", "Fin")]):
        u.step("Abrir «Mi perfil»", "Formulario con situación, actividad y obligaciones.",
               lambda: (env.go(A, "/mi-perfil/"), see(A, "Mi perfil"))[1], A)

        def save_bio():
            fill(A, {"situacion": "autonomo"})
            A.wait_for_timeout(300)
            fill(A, {"bio": "Consultora informática independiente: desarrollo y mantenimiento de software para "
                            "empresas.", "actividad": "Consultoría informática", "epigrafe_iae": "763",
                     "fecha_alta": "2024-03-01", "tipo_actividad": "profesional", "clientes": "empresas",
                     "regimen_irpf": "directa_simplificada", "comunidad_autonoma": "MD",
                     "cifra_negocios_anterior": "48.000"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Rellenar la bio fiscal y guardar", "Mensaje de perfil guardado.", save_bio, A)
        u.step("Revisar las obligaciones calculadas", "Aparecen 303, 390, 130, 100 y la cuota de autónomos.",
               lambda: see(A, "303", "390", "130", "Renta", "autónomos"), A, focus="#obligaciones")
        u.step("Comprobar el botón «Ir a hacerlo» de cada obligación", "Cada modelo enlaza a la Sede de la AEAT.",
               lambda: (A.locator("a:has-text('Ir a hacerlo')").count() >= 4 or
                        (_ for _ in ()).throw(CheckFailed("Faltan enlaces")),
                        f"{A.locator('a:has-text(\"Ir a hacerlo\")').count()} enlaces oficiales")[1], A,
               focus="a:has-text('Ir a hacerlo')")

    # ------------------------------------------------------------------ UAT-04
    with u.scenario("UAT-04", "Ajustes: datos fiscales, apariencia y series de facturación", "Ajustes",
                    "Comprobar que se guardan los datos fiscales que salen en facturas y modelos, el logotipo y "
                    "colores, y que se pueden crear series de facturación.",
                    "Ana García", ["Sesión iniciada."],
                    ["NIF 12345678Z · Ana García López", "Dirección: Calle Mayor 10, 28013 Madrid",
                     "IBAN ES91 2100 0418 4502 0005 1332", "Logo PNG", "Serie nueva «W» (web) formato W{YYYY}-{NUM:4}"],
                    [("Inicio", "Ajustes"), ("Ajustes", "Datos fiscales"), ("Datos fiscales", "Guardar perfil"),
                     ("Guardar perfil", "Apariencia y logo"), ("Apariencia y logo", "Guardar preferencias"),
                     ("Guardar preferencias", "Series"), ("Series", "Crear serie"), ("Crear serie", "Fin")]):
        u.step("Abrir Ajustes", "Pestañas de perfil, apariencia, series, seguridad y MCP.",
               lambda: (env.go(A, "/ajustes/?tab=perfil"), see(A, "Ajustes"))[1], A)

        def save_profile():
            sc = "form[action$='/ajustes/perfil']"
            fill(A, {"nif": "12345678Z", "nombre_fiscal": "Ana García López", "nombre_pila": "Ana", "apellidos": "García López",
                     "nombre_comercial": "Ana García · Consultoría", "direccion": "Calle Mayor 10",
                     "codigo_postal": "28013", "municipio": "Madrid", "provincia": "Madrid", "telefono": "612345678",
                     "email_facturacion": "facturas@anagarcia.es", "iban": "ES9121000418450200051332"}, sc)
            A.locator(f"{sc} button.btn-primary").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Rellenar los datos fiscales y guardar", "Mensaje de perfil guardado.", save_profile, A)

        def save_look():
            env.go(A, "/ajustes/?tab=apariencia")
            sc = "form[action$='/ajustes/apariencia']"
            A.locator(f"{sc} [name='logo']").set_input_files(env.file("logo.png", make_png()))
            if A.locator(f"{sc} [name='invoice_footer']").count():
                A.locator(f"{sc} [name='invoice_footer']").fill("Gracias por su confianza. Pago a 30 días.")
            A.locator(f"{sc} button.btn-primary").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "actualizad")
        u.step("Subir el logotipo y el pie de factura", "Preferencias guardadas.", save_look, A)
        u.step("Ver el logotipo guardado", "La app sirve el logo (imagen).",
               lambda: (A.request.get(env.base + "/ajustes/logo").status == 200 or
                        (_ for _ in ()).throw(CheckFailed("Logo no disponible")),
                        u.hit(env.base + "/ajustes/logo", "GET"), "Logo servido (200)")[2], A)

        def new_series():
            env.go(A, "/ajustes/?tab=series")
            sc = "form[action$='/ajustes/series']"
            forms = A.locator(sc)
            f = forms.last
            f.locator("[name='code']").fill("W")
            if f.locator("[name='description']").count():
                f.locator("[name='description']").fill("Facturas de la tienda web")
            if f.locator("[name='number_format']").count():
                f.locator("[name='number_format']").fill("W{year}-{num:04d}")
            f.locator("button").last.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "Serie guardada")
        u.step("Crear la serie de facturación «W»", "Serie creada y visible en la lista.", new_series, A,
               focus="form[action$='/ajustes/series']")

    # ------------------------------------------------------------------ UAT-05
    with u.scenario("UAT-05", "Contactos: clientes y proveedores", "Facturación",
                    "Comprobar el alta, la validación del NIF, la edición, la búsqueda y el borrado de contactos.",
                    "Ana García", ["Sesión iniciada."],
                    ["Cliente: Acme Soluciones SL · B12345674", "Cliente UE: Digital GmbH · DE123456789 (Alemania)",
                     "Proveedor: Gestoría Peña · 12345678Z", "Arrendador: Inmobiliaria Centro SL · B11111119",
                     "Proveedor UE: Google Ireland Ltd · IE6388047V", "NIF erróneo de prueba: 12345678A"],
                    [("Inicio", "Contactos"), ("Contactos", "Nuevo contacto"), ("Nuevo contacto", "¿NIF válido?"),
                     ("¿NIF válido?", "Aviso de NIF incorrecto", "No"), ("Aviso de NIF incorrecto", "Nuevo contacto"),
                     ("¿NIF válido?", "Contacto guardado", "Sí"), ("Contacto guardado", "Editar / buscar"),
                     ("Editar / buscar", "Eliminar (si no tiene facturas)"), ("Eliminar (si no tiene facturas)", "Fin")]):
        def new_contact(data):
            def f():
                env.go(A, "/contactos/nuevo")
                fill(A, data)
                A.locator("main form button.btn-primary").first.click()
                A.wait_for_load_state("networkidle")
                return expect_flash(A, "guardad")
            return f
        u.step("Dar de alta el cliente Acme Soluciones SL", "Contacto guardado.",
               new_contact({"kind": "cliente", "name": "Acme Soluciones SL", "nif": "B12345674",
                            "address": "Calle Alcalá 100", "postal_code": "28009", "city": "Madrid",
                            "province": "Madrid", "email": "admin@acme.es"}), A)
        u.step("Intentar guardar un proveedor con NIF erróneo (12345678A)", "Aviso de NIF no válido; no se guarda.",
               lambda: (env.go(A, "/contactos/nuevo"),
                        fill(A, {"kind": "proveedor", "name": "Gestoría Peña", "nif": "12345678A"}),
                        A.locator("main form button.btn-primary").first.click(), A.wait_for_load_state(),
                        expect_flash(A, "NIF"))[4], A)
        u.step("Corregir el NIF (12345678Z) y guardar", "Proveedor guardado.",
               lambda: (fill(A, {"nif": "12345678Z", "address": "Calle Colón 3", "postal_code": "46001",
                                 "city": "Valencia", "province": "Valencia"}),
                        A.locator("main form button.btn-primary").first.click(), A.wait_for_load_state(),
                        expect_flash(A, "guardad"))[3], A)
        u.step("Alta de cliente de la UE (Alemania) como operador intracomunitario", "Guardado con país DE.",
               new_contact({"kind": "cliente", "name": "Digital GmbH", "country": "DE", "nif": "DE123456789",
                            "address": "Friedrichstraße 10", "postal_code": "10117", "city": "Berlín",
                            "is_eu_operator": True}), A)
        u.step("Alta del arrendador del local (con referencia catastral)", "Guardado.",
               new_contact({"kind": "proveedor", "name": "Inmobiliaria Centro SL", "nif": "B11111119",
                            "address": "Calle Real 5", "postal_code": "28004", "city": "Madrid",
                            "catastral_ref": "9872023VH5797S0001WX", "property_address": "Calle Real 5, bajo",
                            "property_city": "Madrid", "property_postal_code": "28013"}), A)
        u.step("Alta de proveedor UE (Google Ireland)", "Guardado.",
               new_contact({"kind": "proveedor", "name": "Google Ireland Ltd", "country": "IE",
                            "nif": "IE6388047V", "city": "Dublín", "is_eu_operator": True}), A)
        u.step("Alta de un contacto temporal", "Guardado.",
               new_contact({"kind": "cliente", "name": "Contacto temporal", "nif": "B84444447"}), A)

        def edit_contact():
            env.go(A, "/contactos/?q=Acme")
            A.locator("tr[data-href]").first.click()
            A.wait_for_load_state()
            fill(A, {"phone": "910000000"})
            A.locator("main form button.btn-primary").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Buscar «Acme» y editar su teléfono", "Cambios guardados.", edit_contact, A)

        def del_contact():
            env.go(A, "/contactos/?q=temporal")
            A.locator("tr[data-href]").first.click()
            A.wait_for_load_state()
            A.locator("form[action*='/eliminar'] button").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "eliminad")
        u.step("Eliminar el contacto temporal", "Contacto eliminado.", del_contact, A)
        u.step("Ver la lista de contactos", "Aparecen los cinco contactos de prueba.",
               lambda: (env.go(A, "/contactos/"), see(A, "Acme Soluciones", "Gestoría Peña", "Digital GmbH",
                                                      "Inmobiliaria Centro", "Google Ireland",
                                                      absent=("Contacto temporal",)))[1], A)
        cid = env.q(lambda db: {c.name: c.id for c in __import__("app.models", fromlist=["Contact"]).Contact.query})
        env.ids.update({"c_" + k.split()[0].lower(): v for k, v in cid.items()})

    # ------------------------------------------------------------------ UAT-06
    with u.scenario("UAT-06", "Presupuestos: de la oferta a la factura", "Facturación",
                    "Comprobar el ciclo completo de un presupuesto: crear, PDF, enviado, duplicar, rechazar, "
                    "reabrir, eliminar y aceptar generando la factura.",
                    "Ana García", ["Contactos dados de alta (UAT-05)."],
                    ["Cliente: Acme Soluciones SL", "Línea 1: Análisis funcional · 10 h × 60 € · IVA 21 %",
                     "Línea 2: Desarrollo · 30 h × 50 € · IVA 21 %", "Retención IRPF 15 %"],
                    [("Inicio", "Nuevo presupuesto"), ("Nuevo presupuesto", "Pendiente"),
                     ("Pendiente", "Enviado al cliente"), ("Enviado al cliente", "¿Respuesta del cliente?"),
                     ("¿Respuesta del cliente?", "Rechazado", "No"), ("Rechazado", "Reabrir"),
                     ("Reabrir", "Enviado al cliente"),
                     ("¿Respuesta del cliente?", "Aceptado", "Sí"), ("Aceptado", "Generar factura"),
                     ("Generar factura", "Factura en borrador"), ("Factura en borrador", "Fin")]):
        def new_quote():
            env.go(A, "/presupuestos/nuevo")
            fill(A, {"contact_id": str(env.ids["c_acme"]), "concept": "Desarrollo del portal de clientes",
                     "irpf_rate": "15", "category": "servicios"})
            rows = A.locator("[name='line_desc']")
            rows.nth(0).fill("Análisis funcional")
            A.locator("[name='line_qty']").nth(0).fill("10")
            A.locator("[name='line_price']").nth(0).fill("60")
            A.locator("#addLine").click()
            A.locator("[name='line_desc']").nth(1).fill("Desarrollo")
            A.locator("[name='line_qty']").nth(1).fill("30")
            A.locator("[name='line_price']").nth(1).fill("50")
            A.locator("button[value='save']").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad") + " · " + see(A, "2.100,00")
        u.step("Crear un presupuesto con dos líneas", "Presupuesto guardado: base 2.100 € e IVA 441 €.", new_quote, A)
        env.ids["quote"] = int(re.search(r"/presupuestos/(\d+)", A.url).group(1))
        u.step("Descargar el PDF del presupuesto", "Se descarga un PDF.",
               lambda: _download(A, "a[href*='/pdf?descargar']", "presupuesto"), A)
        u.step("Marcar como enviado", "Estado «Enviado».",
               lambda: (_post(A, "/enviado"), expect_flash(A, "enviado"))[1], A)
        u.step("Duplicar el presupuesto", "Se abre una copia nueva.",
               lambda: (_post(A, "/duplicar"), expect_flash(A, "Copia creada"))[1], A)
        env.ids["quote_dup"] = int(re.search(r"/presupuestos/(\d+)", A.url).group(1))

        def reject():
            env.go(A, f"/presupuestos/{env.ids['quote_dup']}")
            A.locator("button[data-bs-target='#rejBox']").click()
            A.wait_for_timeout(300)
            box = A.locator("#rejBox")
            box.locator("[name='reason']").fill("Presupuesto fuera del alcance")
            box.locator("button.btn-danger").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "rechaz")
        u.step("Rechazar la copia indicando el motivo", "Estado «Rechazado».", reject, A)
        u.step("Reabrir la copia", "Vuelve a pendiente de respuesta.",
               lambda: (_post(A, "/reabrir"), expect_flash(A, "reabiert"))[1], A)
        u.step("Eliminar la copia", "Presupuesto eliminado.",
               lambda: (_post(A, "/eliminar"), expect_flash(A, "eliminad"))[1], A)
        def accept():
            env.go(A, f"/presupuestos/{env.ids['quote']}")
            A.locator("#ci").set_checked(False)
            _post(A, "/aceptar")
            return expect_flash(A, "aceptado")
        u.step("Aceptar el presupuesto original (sin generar aún la factura)", "Estado «Aceptado».", accept, A)
        u.step("Generar la factura desde el presupuesto", "Se crea la factura en borrador con las mismas líneas.",
               lambda: (_post(A, "/facturar"), expect_flash(A, "borrador"),
                        f"Factura creada: {A.url.replace(env.base, '')}")[2], A)
        env.ids["inv_from_quote"] = int(re.search(r"/facturas/(\d+)", A.url).group(1))
        u.step("Ver el listado de presupuestos", "El presupuesto aparece como aceptado/facturado.",
               lambda: (env.go(A, "/presupuestos/"), see(A, "Acme"))[1], A)

    # ------------------------------------------------------------------ UAT-07
    with u.scenario("UAT-07", "Factura emitida: borrador, emisión, PDF y cobro", "Facturación",
                    "Comprobar la creación de facturas emitidas (nacional e intracomunitaria), la numeración al "
                    "emitir, el PDF legal, el control de cobro y la duplicación.",
                    "Ana García", ["Factura en borrador generada desde el presupuesto (UAT-06)."],
                    ["Factura del presupuesto: 2.100 € + IVA 21 % − IRPF 15 %",
                     "Factura nueva a Digital GmbH: 1.500 € · operación intracomunitaria (exenta, art. 25 LIVA)",
                     "Factura nueva a Acme: 3.000 € (para superar el umbral del 347)"],
                    [("Inicio", "Nueva factura"), ("Nueva factura", "Guardar borrador"),
                     ("Guardar borrador", "Editar"), ("Editar", "Emitir"), ("Emitir", "Número definitivo y PDF"),
                     ("Número definitivo y PDF", "¿Cobrada?"), ("¿Cobrada?", "Marcar cobrada", "Sí"),
                     ("¿Cobrada?", "Pendiente de cobro", "No"), ("Marcar cobrada", "Fin"),
                     ("Pendiente de cobro", "Fin")]):
        u.step("Abrir la factura en borrador generada del presupuesto", "Estado «Borrador», sin número definitivo.",
               lambda: (env.go(A, f"/facturas/{env.ids['inv_from_quote']}"), see(A, "Borrador"))[1], A)

        def edit_date():
            env.go(A, f"/facturas/{env.ids['inv_from_quote']}/editar")
            fill(A, {"issue_date": f"{YEAR}-10-15"})
            A.locator("button[value='draft']").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Editar la fecha (15/10) y guardar el borrador", "Borrador actualizado.", edit_date, A)
        u.step("Emitir la factura", "Recibe número correlativo y pasa a «Emitida».",
               lambda: (_post(A, "/emitir"), expect_flash(A, "emitid"), see(A, "Emitida"))[2], A)
        u.step("Descargar el PDF de la factura", "Se descarga el PDF con todos los datos legales.",
               lambda: _download(A, "a[href*='/pdf?descargar']", "factura"), A)
        u.step("Marcar la factura como cobrada", "Estado de cobro «Cobrada».",
               lambda: (_post(A, "/pagada"), expect_flash(A, "cobrad"))[1], A)
        u.step("Desmarcar el cobro (error del usuario)", "Vuelve a «Pendiente de cobro».",
               lambda: (_post(A, "/pagada"), see(A, "Marcar cobrada"))[1], A)
        u.step("Volver a marcarla como cobrada", "Cobrada.",
               lambda: (_post(A, "/pagada"), expect_flash(A, "cobrad"))[1], A)

        def new_invoice(contact_key, desc, qty, price, date, kind=None, irpf="15", vat="21", issue=True):
            def f():
                env.go(A, "/facturas/nueva/emitida")
                vals = {"contact_id": str(env.ids[contact_key]), "issue_date": date, "irpf_rate": irpf}
                fill(A, vals)
                if kind:
                    fill(A, {"operation_kind": kind})
                A.locator("[name='line_desc']").first.fill(desc)
                A.locator("[name='line_qty']").first.fill(str(qty))
                A.locator("[name='line_price']").first.fill(str(price))
                A.locator("[name='line_vat']").first.select_option(vat) if A.locator(
                    "select[name='line_vat']").count() else A.locator("[name='line_vat']").first.fill(vat)
                A.locator("button[value='issue']" if issue else "button[value='draft']").click()
                A.wait_for_load_state("networkidle")
                return expect_flash(A, "emitid" if issue else "guardad")
            return f
        u.step("Emitir factura intracomunitaria a Digital GmbH (1.500 €)", "Emitida sin IVA, con mención legal.",
               new_invoice("c_digital", "Consultoría remota (servicios B2B UE)", 1, 1500, f"{YEAR}-11-05",
                           "intracomunitaria", irpf="0", vat="0"), A)
        u.step("Comprobar el tipo de operación y la mención legal del PDF",
               "Factura F1 intracomunitaria al 0 % y el PDF dice «Inversión del sujeto pasivo».",
               lambda: (see(A, "Intracomunitaria", "0 %"), _pdf_has(A, "sujeto pasivo"))[1], A)
        u.step("Emitir factura a Acme de 3.000 € (diciembre)", "Emitida.",
               new_invoice("c_acme", "Mantenimiento anual", 1, 3000, f"{YEAR}-12-01"), A)
        env.ids["inv_acme2"] = int(re.search(r"/facturas/(\d+)", A.url).group(1))
        u.step("Duplicar la factura", "Se crea un borrador con las mismas líneas para revisar.",
               lambda: (_post(A, "/duplicar"), expect_flash(A, "Copia creada"))[1], A)
        env.ids["inv_dup"] = int(re.search(r"/facturas/(\d+)", A.url).group(1))
        u.step("Eliminar el borrador duplicado", "Borrador eliminado (las emitidas no se pueden borrar).",
               lambda: (env.go(A, f"/facturas/{env.ids['inv_dup']}"), _post(A, "/eliminar"),
                        expect_flash(A, "eliminad"))[2], A)
        u.step("Ver el listado con filtros de cobro", "Lista de facturas con estado de cobro.",
               lambda: (env.go(A, "/facturas/?tipo=emitida"), see(A, "Acme", "Digital"))[1], A)

    # ------------------------------------------------------------------ UAT-08
    with u.scenario("UAT-08", "Factura rectificativa y anulación", "Facturación",
                    "Comprobar que una factura emitida no se borra: se corrige con una rectificativa o se anula.",
                    "Ana García", ["Facturas emitidas (UAT-07)."],
                    ["Factura de 3.000 € a Acme (diciembre)", "Motivo: descuento comercial acordado",
                     "Factura de prueba para anular: 100 €"],
                    [("Inicio", "Factura emitida"), ("Factura emitida", "¿Qué hay que hacer?"),
                     ("¿Qué hay que hacer?", "Crear rectificativa", "Corregir importe"),
                     ("Crear rectificativa", "Rectificativa en borrador"),
                     ("Rectificativa en borrador", "Ajustar y emitir"),
                     ("¿Qué hay que hacer?", "Anular", "Error total"), ("Anular", "Factura anulada"),
                     ("Ajustar y emitir", "Fin"), ("Factura anulada", "Fin")]):
        def rectify():
            env.go(A, f"/facturas/{env.ids['inv_acme2']}")
            A.locator("button[data-bs-target='#rectBox']").click()
            A.wait_for_timeout(300)
            box = A.locator("#rectBox")
            box.locator("[name='reason']").fill("Descuento comercial acordado del 10 %")
            box.locator("button.btn-warning").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "rectificativa")
        u.step("Crear una rectificativa de la factura de 3.000 €", "Se crea la rectificativa en borrador.",
               rectify, A)

        def adjust():
            A.locator("[name='line_price']").first.fill("-300")
            A.locator("[name='line_qty']").first.fill("1")
            A.locator("[name='line_desc']").first.fill("Descuento comercial 10 %")
            A.locator("button[value='issue']").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "emitid")
        u.step("Ajustar la rectificativa a −300 € y emitirla", "Rectificativa emitida (serie R).", adjust, A)
        u.step("Comprobar el enlace a la factura rectificada", "Muestra la factura original rectificada.",
               lambda: see(A, "ectific"), A)

        def to_cancel():
            env.go(A, "/facturas/nueva/emitida")
            fill(A, {"contact_id": str(env.ids["c_acme"]), "issue_date": f"{YEAR}-12-02"})
            A.locator("[name='line_desc']").first.fill("Factura emitida por error")
            A.locator("[name='line_qty']").first.fill("1")
            A.locator("[name='line_price']").first.fill("100")
            A.locator("button[value='issue']").click()
            A.wait_for_load_state("networkidle")
            _post(A, "/anular")
            return expect_flash(A, "anulad")
        u.step("Emitir una factura por error y anularla", "Factura anulada (queda registrada, sin efectos).",
               to_cancel, A)
        u.step("Ver la factura anulada en el listado", "Estado «Anulada».",
               lambda: (env.go(A, "/facturas/?tipo=emitida"), see(A, "Anulada"))[1], A)

    # ------------------------------------------------------------------ UAT-09
    with u.scenario("UAT-09", "Facturas recibidas (gastos) con justificante", "Facturación",
                    "Comprobar el registro de gastos con retención, alquiler de local, compras a la UE (inversión del "
                    "sujeto pasivo), deducibilidad parcial, bienes de inversión, alta rápida de proveedor y pago.",
                    "Ana García", ["Proveedores dados de alta (UAT-05)."],
                    ["Gestoría Peña: 300 € + IVA − IRPF 15 % (servicios profesionales)",
                     "Inmobiliaria Centro: alquiler del local 800 € + IVA − IRPF 19 %",
                     "Google Ireland: 120 € (servicio UE, inversión del sujeto pasivo)",
                     "Teléfono móvil: 60 € + IVA, deducible al 50 %", "Ordenador portátil: 1.200 € (bien de inversión)",
                     "Proveedor nuevo desde el formulario: Papelería Sol SL · B87654331"],
                    [("Inicio", "Registrar gasto"), ("Registrar gasto", "¿Proveedor existe?"),
                     ("¿Proveedor existe?", "Alta rápida de proveedor", "No"),
                     ("Alta rápida de proveedor", "Datos del gasto"), ("¿Proveedor existe?", "Datos del gasto", "Sí"),
                     ("Datos del gasto", "Adjuntar justificante"), ("Adjuntar justificante", "Guardar gasto"),
                     ("Guardar gasto", "¿Pagado?"), ("¿Pagado?", "Marcar pagada", "Sí"), ("Marcar pagada", "Fin"),
                     ("¿Pagado?", "Fin", "No")]):
        def received(contact_key, number, date, desc, price, category, irpf="0", vat="21", extra=None, file=None):
            def f():
                env.go(A, "/facturas/nueva/recibida")
                fill(A, {"contact_id": str(env.ids[contact_key]), "number": number, "issue_date": date,
                         "category": category, "irpf_rate": irpf})
                for k, v in (extra or {}).items():
                    fill(A, {k: v})
                A.locator("[name='line_desc']").first.fill(desc)
                A.locator("[name='line_qty']").first.fill("1")
                A.locator("[name='line_price']").first.fill(str(price))
                sel = A.locator("[name='line_vat']").first
                sel.select_option(vat) if sel.evaluate("e=>e.tagName") == "SELECT" else sel.fill(vat)
                if file:
                    A.locator("[name='file']").set_input_files(file)
                A.locator("main button[type=submit]:has-text('Guardar gasto')").click()
                A.wait_for_load_state("networkidle")
                return expect_flash(A, "guardad")
            return f
        u.step("Registrar la factura de la gestoría con retención y su PDF", "Gasto guardado con el justificante.",
               received("c_gestoría", "GP-2026-120", f"{YEAR}-10-20", "Asesoría fiscal y contable 4T", 300,
                        "servicios_profesionales", irpf="15",
                        file=env.file("factura_gestoria.pdf", make_pdf("Factura GP-2026-120"))), A)
        env.ids["rec_gestoria"] = int(re.search(r"/facturas/(\d+)", A.url).group(1)) if "/facturas/" in A.url else None
        u.step("Registrar el alquiler del local con retención del 19 %", "Gasto guardado (alimenta el 115).",
               received("c_inmobiliaria", "AL-12", f"{YEAR}-12-01", "Alquiler local diciembre", 800, "alquiler",
                        irpf="19"), A)
        u.step("Registrar un servicio de Google Ireland (inversión del sujeto pasivo)",
               "Gasto guardado como adquisición intracomunitaria de servicios.",
               received("c_google", "GI-998877", f"{YEAR}-11-30", "Google Workspace", 120, "software", vat="21",
                        extra={"operation_kind": "intracomunitaria"}), A)
        u.step("Registrar el móvil deducible al 50 %", "Gasto guardado con deducibilidad parcial.",
               received("c_gestoría", "TEL-11", f"{YEAR}-11-10", "Línea móvil", 60, "suministros",
                        extra={"deductible_pct": "50"}), A)
        u.step("Registrar un ordenador como bien de inversión", "Gasto guardado como bien de inversión.",
               received("c_gestoría", "PC-77", f"{YEAR}-10-05", "Ordenador portátil", 1200, "inversion",
                        extra={"is_investment_good": True}), A)

        def quick_contact():
            env.go(A, "/facturas/nueva/recibida")
            A.locator("button[data-bs-target='#quickContact']").click()
            A.wait_for_timeout(500)
            m = A.locator("#quickContact")
            m.locator("[name='name']").fill("Papelería Sol SL")
            m.locator("[name='nif']").fill("B87654331")
            m.locator("button.btn-primary").click()
            A.wait_for_timeout(1200)
            sel = A.locator("#contactSelect option:checked").inner_text()
            if "Papelería" not in sel:
                raise CheckFailed(f"El proveedor nuevo no quedó seleccionado ({sel})")
            return f"Proveedor creado y seleccionado: {sel}"
        u.step("Dar de alta un proveedor nuevo sin salir del formulario", "Queda creado y seleccionado.",
               quick_contact, A, focus="#contactSelect")

        def finish_quick():
            fill(A, {"number": "PS-55", "issue_date": f"{YEAR}-12-03", "category": "material_oficina"})
            A.locator("[name='line_desc']").first.fill("Material de oficina")
            A.locator("[name='line_qty']").first.fill("1")
            A.locator("[name='line_price']").first.fill("45")
            A.locator("main button[type=submit]:has-text('Guardar gasto')").click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "guardad")
        u.step("Completar y guardar el gasto de la papelería", "Gasto guardado.", finish_quick, A)
        u.step("Marcar el gasto como pagado", "Estado «Pagada».",
               lambda: (_post(A, "/pagada"), expect_flash(A, "pagad"))[1], A)
        u.step("Ver el listado de gastos", "Aparecen los seis gastos con retenciones y deducibilidad.",
               lambda: (env.go(A, "/facturas/?tipo=recibida"), see(A, "Gestoría", "Inmobiliaria", "Google",
                                                                    "Papelería"))[1], A)

    # ------------------------------------------------------------------ UAT-10
    with u.scenario("UAT-10", "Documentos y justificantes", "Facturación",
                    "Comprobar la subida, consulta, vinculación a una factura, descarga y borrado de documentos.",
                    "Ana García", ["Facturas registradas (UAT-07 y UAT-09)."],
                    ["Ticket de compra en PDF", "Factura a vincular: la de Acme de 3.000 €"],
                    [("Inicio", "Documentos"), ("Documentos", "Subir"), ("Subir", "Ver / información"),
                     ("Ver / información", "Vincular a factura"), ("Vincular a factura", "Descargar"),
                     ("Descargar", "Eliminar"), ("Eliminar", "Fin")]):
        def upload():
            env.go(A, "/documentos/")
            A.locator("form[action$='/documentos/subir'] input[type=file]").set_input_files(
                env.file("ticket_compra.pdf", make_pdf("Ticket de compra")))
            A.locator("form[action$='/documentos/subir'] button").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "subid")
        u.step("Subir un justificante en PDF", "Documento subido.", upload, A)
        doc_id = env.q(lambda db: __import__("app.models", fromlist=["Document"]).Document.query.order_by(
            __import__("app.models", fromlist=["Document"]).Document.id.desc()).first().id)
        u.step("Ver el documento", "Se abre el PDF.",
               lambda: (A.request.get(env.base + f"/documentos/{doc_id}/ver").status == 200 or
                        (_ for _ in ()).throw(CheckFailed("No se abre")),
                        u.hit(env.base + f"/documentos/{doc_id}/ver", "GET"), "Visor: 200 application/pdf")[2], A)
        u.step("Consultar la información del documento", "Muestra nombre, tamaño y vínculos.",
               lambda: (A.request.get(env.base + f"/documentos/{doc_id}/info").ok or
                        (_ for _ in ()).throw(CheckFailed("Sin info")),
                        u.hit(env.base + f"/documentos/{doc_id}/info", "GET"), "Información disponible")[2], A)

        def link():
            env.go(A, "/documentos/")
            f = A.locator(f"form[action$='/documentos/{doc_id}/vincular']")
            if not f.count():
                raise CheckFailed("No hay formulario de vincular")
            f.locator("select[name='invoice_id']").first.select_option(str(env.ids["inv_acme2"]))
            f.locator("button").first.click()
            A.wait_for_load_state("networkidle")
            return expect_flash(A, "vincul")
        u.step("Vincular el documento a la factura de Acme", "Documento vinculado.", link, A)
        u.step("Descargar el documento", "Se descarga el original.",
               lambda: (A.request.get(env.base + f"/documentos/{doc_id}/descargar").ok or
                        (_ for _ in ()).throw(CheckFailed("No descarga")),
                        u.hit(env.base + f"/documentos/{doc_id}/descargar", "GET"), "Descarga correcta")[2], A)
        u.step("Eliminar el documento", "Documento eliminado.",
               lambda: (env.go(A, "/documentos/"),
                        A.locator(f"form[action$='/documentos/{doc_id}/eliminar'] button").first.click(),
                        A.wait_for_load_state("networkidle"), expect_flash(A, "eliminad"))[3], A)


# ---------------------------------------------------------------------- ayudas
def _post(page, action_suffix: str, scope="main"):
    page.locator(f"{scope} form[action$='{action_suffix}'] button").first.click()
    page.wait_for_load_state("networkidle")


def _download(page, selector: str, what: str) -> str:
    with page.expect_download() as d:
        page.locator(selector).first.click()
    dl = d.value
    path = dl.path()
    size = path.stat().st_size if hasattr(path, "stat") else __import__("os").path.getsize(path)
    head = open(path, "rb").read(5)
    if what in {"factura", "presupuesto"} and head != b"%PDF-":
        raise CheckFailed(f"El fichero no es un PDF ({head!r})")
    return f"Descargado «{dl.suggested_filename}» ({size:,} bytes)".replace(",", ".")


def _pdf_has(page, text: str) -> str:
    from pypdf import PdfReader

    with page.expect_download() as d:
        page.locator("a[href*='/pdf?descargar']").first.click()
    content = " ".join(p.extract_text() or "" for p in PdfReader(d.value.path()).pages)
    if text.lower() not in content.lower():
        raise CheckFailed(f"El PDF no contiene «{text}»")
    return f"El PDF contiene «{text}»"
