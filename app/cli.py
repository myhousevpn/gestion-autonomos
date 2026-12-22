"""Flask CLI commands.

    flask init-db                 Crea las tablas (alternativa rápida a `flask db upgrade`)
    flask create-admin            Crea un usuario administrador de forma interactiva
    flask send-reminders          Envía avisos por e-mail de plazos próximos (tarea programada diaria)
    flask verifactu-send          Remite a la AEAT los registros Verifactu pendientes (tarea programada)
    flask seed-demo EMAIL         Carga datos de ejemplo en la cuenta indicada (solo para probar)
    flask check-production        Comprueba que la instalación está lista para producción
    flask purge-audit             Aplica el plazo de conservación del registro de actividad
    flask encrypt-data            Cifra los datos sensibles de trabajadores que sigan en claro
    flask db-backup --uploads     Copia de la base de datos y de los documentos subidos
"""
from __future__ import annotations

import random
import smtplib
from datetime import date, datetime, timedelta
from decimal import Decimal
from email.message import EmailMessage

import click
from flask import current_app

from .extensions import db
from .models import Contact, Invoice, InvoiceLine, InvoiceSeries, TaxProfile, User, UserSettings


def register_cli(app):
    @app.cli.command("fuentes-md")
    @click.option("--out", default="docs/FUENTES_OFICIALES.md", show_default=True)
    def fuentes_md(out):
        """Regenera el documento de fuentes oficiales a partir del catálogo de la app."""
        from pathlib import Path

        from .legal.sources import all_sources, markdown

        Path(out).write_text(markdown(), encoding="utf-8")
        click.echo(f"{len(all_sources())} fuentes escritas en {out}")

    @app.cli.command("init-db")
    def init_db():
        """Crea todas las tablas y anota la versión del esquema (para que «flask db upgrade» funcione después)."""
        from flask_migrate import stamp
        from sqlalchemy import inspect

        if "alembic_version" in inspect(db.engine).get_table_names():
            raise click.ClickException("La base de datos ya está creada: para actualizarla usa «flask --app wsgi db upgrade».")
        db.create_all()
        stamp()  # sin esto, la siguiente «db upgrade» intentaría crear tablas que ya existen
        click.echo("Tablas creadas.")

    @app.cli.command("db-backup")
    @click.option("--dir", "folder", default=None, help="Carpeta destino (por defecto instance/backups).")
    @click.option("--keep", default=14, show_default=True, help="Copias que se conservan.")
    @click.option("--uploads", is_flag=True, help="Además, archiva los documentos subidos (facturas, justificantes).")
    def db_backup(folder, keep, uploads):
        """Copia de seguridad en caliente de la base SQLite (segura con WAL y con usuarios conectados)."""
        import os
        import tarfile
        from pathlib import Path

        from .sqlite_tuning import backup

        if uploads:
            # Los documentos no están en la base de datos: sin ellos una restauración quedaría incompleta.
            dest = Path(folder or Path(app.instance_path) / "backups")
            dest.mkdir(parents=True, exist_ok=True)
            source = Path(app.config["UPLOAD_FOLDER"])
            archive = dest / f"uploads-{datetime.now():%Y%m%d-%H%M%S}.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                if source.exists():
                    tar.add(source, arcname="uploads")
            os.chmod(archive, 0o600)
            stale = sorted(dest.glob("uploads-*.tar.gz"))[:-keep] if keep > 0 else []
            for f in stale:
                f.unlink()
            click.echo(f"Documentos archivados: {archive} ({archive.stat().st_size // 1024} KB). "
                       f"Eliminados {len(stale)} antiguos.")

        if db.engine.dialect.name != "sqlite":
            # No es un error (la tarea programada sigue con lo siguiente): con MySQL las copias las hace el servidor
            click.echo("Solo para SQLite: con MySQL usa las copias de tu servidor de base de datos.")
            return
        dest_dir = Path(folder or Path(app.instance_path) / "backups")
        path = backup(db.engine, dest_dir / f"app-{datetime.now():%Y%m%d-%H%M%S}.db")
        old = sorted(dest_dir.glob("app-*.db"))[:-keep] if keep > 0 else []
        for f in old:
            f.unlink()
        click.echo(f"Copia creada: {path} ({path.stat().st_size // 1024} KB). Eliminadas {len(old)} antiguas.")

    @app.cli.command("db-maintenance")
    def db_maintenance():
        """Comprueba la integridad, vuelca el WAL al fichero principal y optimiza (SQLite)."""
        from .sqlite_tuning import maintenance

        if db.engine.dialect.name != "sqlite":
            click.echo("Solo para SQLite: nada que hacer.")
            return
        info = app.extensions.get("sqlite_tuning", {})
        click.echo(f"Modo: {info.get('journal_mode')} ({info.get('reason')}); busy_timeout "
                   f"{info.get('busy_timeout_ms')} ms; synchronous {info.get('synchronous')}.")
        out = maintenance(db.engine)
        click.echo(f"Integridad: {out['integrity_check']}; errores de claves foráneas: {out['foreign_key_errors']}.")
        if "checkpoint" in out:
            click.echo(f"WAL volcado: {out['checkpoint']['checkpointed']} de {out['checkpoint']['log_frames']} páginas.")
        if out["integrity_check"] != "ok" or out["foreign_key_errors"]:
            raise click.ClickException("La base de datos tiene problemas: restaura la última copia de seguridad.")

    @app.cli.command("encrypt-data")
    def encrypt_data():
        """Cifra los datos sensibles de trabajadores que sigan guardados en claro (instalaciones antiguas)."""
        from .crypto_fields import encrypt_pending

        done = encrypt_pending()
        db.session.commit()
        click.echo(f"Datos sensibles cifrados en {done} fila(s)." if done else "No quedaba ningún dato en claro.")

    @app.cli.command("purge-audit")
    def purge_audit():
        """Aplica el plazo de conservación del registro de actividad (también se hace sola al iniciar sesión)."""
        from .security import purge_audit_log

        anon, gone = purge_audit_log(force=True)
        db.session.commit()
        click.echo(f"Registro de actividad: {anon} eventos sin IP, {gone} eventos eliminados.")

    @app.cli.command("check-production")
    def check_production():
        """Lista de comprobación antes de abrir la app al público: configuración, base de datos y textos legales."""
        import os
        import stat
        from pathlib import Path

        from sqlalchemy import inspect, text

        from .legal.operator import missing

        cfg = app.config
        errors: list[str] = []
        warnings: list[str] = []
        ok: list[str] = []

        def check(cond, good, bad, fatal=True):
            (ok if cond else errors if fatal else warnings).append(good if cond else bad)

        key = cfg["SECRET_KEY"]
        check(len(key) >= 32 and "cambia-esto" not in key, "SECRET_KEY larga y propia.",
              "SECRET_KEY es corta o es la del ejemplo: genera una con "
              "python -c \"import secrets; print(secrets.token_urlsafe(64))\".")
        check(not app.debug and cfg.get("ENV_NAME", "production") == "production", "Modo producción (sin depuración).",
              "FLASK_ENV no es «production»: el modo de desarrollo muestra trazas y relaja las cookies.")
        check(cfg["SESSION_COOKIE_SECURE"], "Cookie de sesión solo por HTTPS.",
              "SESSION_COOKIE_SECURE está desactivado: la sesión viajaría sin cifrar.")
        base = cfg["PUBLIC_BASE_URL"]
        check(base.startswith("https://"), f"PUBLIC_BASE_URL con HTTPS ({base}).",
              "PUBLIC_BASE_URL vacía o sin https://: los enlaces del asistente de IA y del calendario saldrían mal.")
        lack = missing()
        check(not lack, "Datos del titular configurados (aviso legal y privacidad).",
              "Faltan datos del titular para el aviso legal (art. 10 LSSI) y la política de privacidad (art. 13 RGPD): "
              + ", ".join(lack) + ".")
        check(bool(cfg.get("HOSTING_PROVIDER")), "Proveedor de alojamiento indicado en la política de privacidad.",
              "HOSTING_PROVIDER y HOSTING_LOCATION vacíos: indica quién aloja los datos y dónde (art. 13.1.e-f RGPD).",
              fatal=False)

        try:
            db.session.execute(text("SELECT 1"))
            insp = inspect(db.engine)
            tables = set(insp.get_table_names())
            lacking = [t.name for t in db.metadata.sorted_tables if t.name not in tables]
            missing_cols = [f"{t.name}.{c.name}" for t in db.metadata.sorted_tables if t.name in tables
                            for c in t.columns if c.name not in {x["name"] for x in insp.get_columns(t.name)}]
            check(not lacking and not missing_cols, "Esquema de la base de datos al día.",
                  "La base de datos no está al día (ejecuta «flask --app wsgi db upgrade»): faltan "
                  + ", ".join(lacking + missing_cols) + ".")
            if not lacking and not missing_cols:
                check(User.query.filter_by(role="admin").count() > 0, "Hay al menos un administrador.",
                      "No hay ningún administrador: créalo con «flask --app wsgi create-admin».")
                from .crypto_fields import pending_plaintext

                plain = pending_plaintext()
                check(plain == 0, "Datos sensibles de los trabajadores cifrados en reposo.",
                      f"Hay {plain} trabajador(es) con datos sensibles sin cifrar: ejecuta "
                      "«flask --app wsgi encrypt-data».")
                requests_pending = User.query.filter(User.deletion_requested_at.isnot(None)).count()
                check(requests_pending == 0, "Sin solicitudes de baja pendientes.",
                      f"Hay {requests_pending} solicitud(es) de baja sin atender (plazo de un mes, art. 12.3 RGPD): "
                      "revísalas en Usuarios.", fatal=False)
        except Exception as exc:  # noqa: BLE001 - se informa al operador
            db.session.rollback()
            errors.append("No se puede usar la base de datos: " + str(exc).splitlines()[0])

        if db.engine.dialect.name == "sqlite":
            info = app.extensions.get("sqlite_tuning", {})
            ok.append(f"SQLite en modo {info.get('journal_mode')} ({info.get('reason')}).")
            backups = Path(app.instance_path) / "backups"
            recent = sorted(backups.glob("app-*.db")) if backups.exists() else []
            check(bool(recent), f"Hay copias de seguridad ({len(recent)}; la última, {recent[-1].name if recent else ''}).",
                  "No hay copias de seguridad: programa «flask --app wsgi db-backup --uploads» a diario.", fatal=False)
            docs = sorted(backups.glob("uploads-*.tar.gz")) if backups.exists() else []
            check(bool(docs), "Hay copia de los documentos subidos.",
                  "No hay copia de los documentos subidos (facturas, justificantes): añade «--uploads» a la copia.",
                  fatal=False)

        env_file = Path(app.root_path).parent / ".env"
        if env_file.exists() and os.name == "posix":
            mode = stat.S_IMODE(env_file.stat().st_mode)
            check(not mode & 0o077, "El fichero .env solo lo puede leer su propietario.",
                  f"El fichero .env tiene permisos {oct(mode)[2:]}: ejecuta «chmod 600 .env».", fatal=False)
        upload = Path(cfg["UPLOAD_FOLDER"])
        check(upload.exists() and os.access(upload, os.W_OK), "Carpeta de documentos subidos escribible.",
              f"No se puede escribir en la carpeta de documentos ({upload}).")
        static = Path(app.static_folder).resolve()
        check(static not in upload.resolve().parents and upload.resolve() != static,
              "Los documentos subidos están fuera de la zona pública.",
              "UPLOAD_FOLDER está dentro de /static: cualquiera podría descargar los documentos.")
        check(bool(cfg["MAIL_SERVER"]), "Correo configurado para los recordatorios.",
              "MAIL_SERVER vacío: no se enviarán recordatorios por correo (opcional).", fatal=False)

        for line in ok:
            click.secho("  ✔ " + line, fg="green")
        for line in warnings:
            click.secho("  ! " + line, fg="yellow")
        for line in errors:
            click.secho("  ✘ " + line, fg="red")
        click.echo(f"\n{len(ok)} correctas, {len(warnings)} avisos, {len(errors)} errores.")
        if errors:
            raise click.ClickException("La instalación NO está lista para producción: corrige los errores marcados con ✘.")
        click.echo("Lista para producción." + (" Revisa los avisos." if warnings else ""))

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt="Nombre")
    @click.password_option(prompt="Contraseña")
    def create_admin(email, name, password):
        from .auth.routes import ensure_user_rows
        from .security import hash_password, password_problems

        problems = password_problems(password)
        if problems:
            raise click.ClickException(" ".join(problems))
        if User.query.filter_by(email=email.lower()).first():
            raise click.ClickException("Ya existe un usuario con ese e-mail.")
        u = User(email=email.lower(), name=name, password_hash=hash_password(password), role="admin")
        db.session.add(u)
        db.session.flush()
        ensure_user_rows(u)
        db.session.commit()
        click.echo(f"Administrador {email} creado. Configurará el 2FA en su primer acceso.")

    @app.cli.command("send-reminders")
    def send_reminders():
        """Daily scheduled task: e-mail upcoming deadlines to users who opted in."""
        from .fiscal.calendar import upcoming
        from .fiscal.catalog import MODELS
        from .fiscal.routes import deadline_status, filings_map
        from .tenancy import holder_name
        from .utils import period_label

        cfg = current_app.config
        if not cfg["MAIL_SERVER"]:
            click.echo("MAIL_SERVER no configurado: no se envían correos.")
            return
        if not (cfg["MAIL_FROM"] or cfg["MAIL_USERNAME"]):
            click.echo("MAIL_FROM no configurado: no se envían correos sin remitente.")
            return
        sent = failed = 0
        for s in UserSettings.query.filter_by(email_reminders=True).all():
            user = db.session.get(User, s.user_id)
            if not user or not user.is_active:
                continue
            owner = db.session.get(User, user.account_id)  # los avisos de una sociedad van a quien la lleva
            if not owner or not owner.is_active:
                continue
            profile = TaxProfile.query.filter_by(user_id=user.id).first()
            filings = filings_map(user.id)
            today = date.today()
            due = [d for d in upcoming(profile, today, s.reminder_days_before)
                   if deadline_status(d, filings, today) != "presentado" and
                   (d.end - today).days in {s.reminder_days_before, 3, 1, 0}]
            if not due:
                continue
            whose = f" de {holder_name(user)}" if user.is_entity else ""
            body = ["Hola " + owner.name + ",", "", f"Tienes estos plazos fiscales próximos{whose}:", ""]
            for d in due:
                body.append(f"• Modelo {d.model} ({period_label(d.period)} {d.fiscal_year}) — "
                            f"último día {d.end:%d/%m/%Y}. {MODELS[d.model].url}")
            body += ["", "Marca cada modelo como «Presentado» en la app cuando lo envíes.", "", "Gestión Autónomos"]
            msg = EmailMessage()
            msg["Subject"] = f"Recordatorio: {len(due)} modelo(s) de Hacienda por presentar{whose}"
            msg["From"] = cfg["MAIL_FROM"] or cfg["MAIL_USERNAME"]
            msg["To"] = owner.email
            msg.set_content("\n".join(body))
            try:
                with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=30) as smtp:
                    if cfg["MAIL_USE_TLS"]:
                        smtp.starttls()
                    if cfg["MAIL_USERNAME"]:
                        smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                    smtp.send_message(msg)
                sent += 1
            except (smtplib.SMTPException, OSError) as exc:  # un buzón que falla no deja sin aviso a los demás
                failed += 1
                click.echo(f"No se pudo enviar el recordatorio del usuario {user.id}: {exc}", err=True)
        click.echo(f"Recordatorios enviados: {sent}" + (f"; fallidos: {failed}" if failed else ""))

    @app.cli.command("verifactu-send")
    def verifactu_send():
        """Scheduled task: submit pending Verifactu records for every user with Verifactu enabled."""
        from .verifactu.sender import send_pending

        for s in UserSettings.query.filter_by(verifactu_enabled=True).all():
            result = send_pending(s.user_id)
            click.echo(f"Usuario {s.user_id}: {result}")

    @app.cli.command("seed-demo")
    @click.argument("email")
    def seed_demo(email):
        """Load realistic demo data (clients, suppliers, invoices) into an existing account."""
        from .invoices import services

        user = User.query.filter_by(email=email.lower()).first()
        if not user:
            raise click.ClickException("Usuario no encontrado.")
        p = TaxProfile.query.filter_by(user_id=user.id).first()
        if not p.nif:
            p.nif, p.nombre_fiscal = "12345678Z", user.name
            parts = user.name.split(" ", 1)
            p.nombre_pila, p.apellidos = parts[0], (parts[1] if len(parts) > 1 else "")
            p.direccion, p.codigo_postal, p.municipio, p.provincia = "Calle Mayor 1", "28013", "Madrid", "Madrid"
            p.actividad, p.epigrafe_iae = "Consultoría informática", "763"
            p.obligado_111 = p.obligado_115 = p.obligado_349 = True
            p.rendimiento_neto_anterior = Decimal("18000")
        rnd = random.Random(42)
        clients = [Contact(user_id=user.id, kind="cliente", name=n, nif=nif, country=c, is_eu_operator=c != "ES",
                           city=city, address="Calle Principal 1", postal_code="28001" if c == "ES" else "10115")
                   for n, nif, c, city in [("Acme Soluciones S.L.", "B12345674", "ES", "Madrid"),
                                           ("Logística Norte S.A.", "A58818501", "ES", "Bilbao"),
                                           ("Estudio Creativo Sur S.L.", "B87654323", "ES", "Sevilla"),
                                           ("Digital GmbH", "DE123456789", "DE", "Berlín")]]
        suppliers = [Contact(user_id=user.id, kind="proveedor", name=n, nif=nif, country=c, is_eu_operator=c != "ES",
                             catastral_ref=cat, address="Calle Comercio 2", postal_code="28004" if c == "ES" else "D04",
                             property_address="Calle Mayor 1" if cat else None, property_city="Madrid" if cat else None,
                             property_postal_code="28013" if cat else None)
                     for n, nif, c, cat in [("Inmobiliaria Centro S.L.", "B11111119", "ES", "9872023VH5797S0001WX"),
                                            ("Gestoría López", "50000001J", "ES", None),
                                            ("Telefónica de España S.A.U.", "A82018474", "ES", None),
                                            ("Google Ireland Ltd", "IE6388047V", "IE", None),
                                            ("Seguridad Social (RETA)", "Q2827003A", "ES", None)]]
        db.session.add_all(clients + suppliers)
        db.session.flush()
        series = InvoiceSeries.query.filter_by(user_id=user.id, is_default=True).first()
        year = date.today().year
        d = date(year, 1, 8)
        while d <= date.today():
            client = rnd.choice(clients)
            inv = Invoice(user_id=user.id, direction="emitida", status="borrador", series_id=series.id,
                          issue_date=d, year=d.year, category="servicios",
                          operation_kind="intracomunitaria" if client.country != "ES" else "nacional",
                          irpf_rate=Decimal("15") if client.country == "ES" else Decimal("0"),
                          concept="Servicios de consultoría")
            services.contact_snapshot(inv, client)
            inv.lines.append(InvoiceLine(position=0, description="Horas de consultoría", quantity=Decimal(rnd.randint(10, 40)),
                                         unit_price=Decimal("55"), vat_rate=Decimal("0") if client.country != "ES" else Decimal("21")))
            inv.recompute_totals()
            db.session.add(inv)
            db.session.flush()
            services.issue(inv)
            if rnd.random() < 0.7:
                inv.status, inv.paid_date = "pagada", d + timedelta(days=20)
            for sup, base, vat, irpf, cat, kind in [
                (suppliers[0], Decimal("650"), Decimal("21"), Decimal("19"), "alquiler", "nacional"),
                (suppliers[2], Decimal("49.50"), Decimal("21"), Decimal("0"), "suministros", "nacional"),
                (suppliers[4], Decimal("310"), Decimal("0"), Decimal("0"), "seguridad_social", "nacional"),
            ] + ([(suppliers[1], Decimal("90"), Decimal("21"), Decimal("15"), "servicios_profesionales", "nacional"),
                  (suppliers[3], Decimal(rnd.randint(80, 200)), Decimal("21"), Decimal("0"), "publicidad", "intracomunitaria")]
                 if d.month % 3 == 0 else []):
                r = Invoice(user_id=user.id, direction="recibida", status="pagada", number=f"{sup.name[:3].upper()}-{d:%y%m}",
                            issue_date=d.replace(day=min(d.day + 2, 28)), year=d.year, category=cat, operation_kind=kind,
                            irpf_rate=irpf, concept=cat.replace("_", " ").capitalize())
                services.contact_snapshot(r, sup)
                r.lines.append(InvoiceLine(position=0, description=r.concept, quantity=Decimal(1), unit_price=base, vat_rate=vat))
                r.recompute_totals()
                db.session.add(r)
            d = (d.replace(day=1) + timedelta(days=32)).replace(day=8)
        db.session.commit()
        p.situacion, p.tipo_actividad, p.clientes = "autonomo", "profesional", "mixto"
        p.actividad, p.epigrafe_iae, p.comunidad_autonoma = "Diseño gráfico y desarrollo web", "844", "VC"
        p.bio = ("Diseñadora gráfica y desarrolladora web freelance en Valencia. Trabajo desde casa para agencias "
                 "españolas y algún cliente de Alemania. Alquilo un piso que heredé.")
        p.paga_profesionales = p.alquila_local = p.operaciones_ue = p.operaciones_347 = True
        from .fiscal.obligations import derive
        derive(p)
        p.perfil_revisado_at = datetime.now()
        db.session.commit()
        _seed_rental(user, year)
        _seed_finance(user, year)
        _seed_quotes(user)
        click.echo("Datos de ejemplo cargados.")


def _seed_quotes(user) -> None:
    """Presupuestos de ejemplo en cada estado (enviado, aceptado y facturado, rechazado, caducado)."""
    from werkzeug.datastructures import MultiDict

    from .models import Quote
    from .quotes import services as qs

    if Quote.query.filter_by(user_id=user.id).first():
        return
    clients = Contact.query.filter_by(user_id=user.id, kind="cliente").order_by(Contact.id).all()
    if not clients:
        return
    today = date.today()
    plans = [
        (clients[0], "Rediseño de la web corporativa", [("Diseño de la nueva web (UX/UI)", 1, 1800),
                                                         ("Desarrollo y maquetación", 40, 45)], "enviado", 5),
        (clients[1 % len(clients)], "Mantenimiento anual", [("Bolsa de horas de mantenimiento", 20, 50)], "facturar", 20),
        (clients[2 % len(clients)], "Identidad visual", [("Logotipo y manual de marca", 1, 950)], "rechazado", 40),
        (clients[0], "Campaña de verano", [("Creatividades para redes sociales", 12, 35)], "enviado", 50),
    ]
    for contact, concept, lines, action, ago in plans:
        form = MultiDict({"contact_id": str(contact.id), "issue_date": (today - timedelta(days=ago)).isoformat(),
                          "valid_until": (today - timedelta(days=ago) + timedelta(days=30)).isoformat(),
                          "category": "servicios", "operation_kind": "nacional" if contact.country == "ES"
                          else "intracomunitaria", "irpf_rate": "15" if contact.country == "ES" else "0",
                          "concept": concept, "conditions": "50 % a la aceptación y 50 % a la entrega.",
                          "payment_method": "Transferencia bancaria"})
        for desc, qty, price in lines:
            form.add("line_desc", desc)
            form.add("line_qty", str(qty))
            form.add("line_price", str(price))
            form.add("line_discount", "0")
            form.add("line_vat", "21" if contact.country == "ES" else "0")
            form.add("line_surcharge", "0")
        q = qs.fill(qs.new_quote(user.id), form, user.id)
        db.session.add(q)
        qs.mark_sent(q)
        if action == "rechazado":
            qs.reject(q, "Han elegido otra propuesta")
        elif action == "facturar":
            qs.accept(q, create_invoice=True, issue_now=True)
    db.session.commit()


def _seed_rental(user, year: int) -> None:
    """Un piso alquilado de ejemplo con contrato, mensualidades y gastos de este año y del anterior."""
    from .models import Lease, Property, RentalExpense
    from .rentals.routes import generate_monthly_incomes

    if Property.query.filter_by(user_id=user.id).first():
        return
    p = Property(user_id=user.id, alias="Piso calle Olivo 12, 3.º A", use="vivienda", urban=True,
                 catastral_ref="9872023VH5797S0001WX", address="Calle Olivo 12, 3.º A", postal_code="46001",
                 city="Valencia", province="Valencia", ownership_pct=Decimal("100"), acquisition_kind="onerosa",
                 acquisition_date=date(2016, 4, 12), acquisition_price=Decimal("135000"),
                 acquisition_costs=Decimal("11800"), cadastral_value=Decimal("62400"),
                 cadastral_building_value=Decimal("38900"), cadastral_revised=True, depreciation_pct=Decimal("3"))
    db.session.add(p)
    db.session.flush()
    lz = Lease(user_id=user.id, property_id=p.id, tenant_name="Laura Gómez Ruiz", tenant_nif="12345678Z",
               kind="vivienda", contract_date=date(year - 1, 2, 20), start_date=date(year - 1, 3, 1),
               monthly_rent=Decimal("850"), vat_rate=Decimal(0), withholding_rate=Decimal(0), young_tenant=True,
               price_limit="sin_limite")
    db.session.add(lz)
    db.session.flush()
    for y in (year - 1, year):
        generate_monthly_incomes(lz, y)
        for m, cat, amount, alloc, prov, nif in (
                (6, "tributos", "412.60", "anual", "Ayuntamiento", None),
                (1, "comunidad", "720.00", "anual", "Comunidad de propietarios", None),
                (3, "seguros", "236.40", "anual", "Aseguradora Hogar", None),
                (12, "intereses", "1840.00", "anual", "Banco", None),
                (4, "servicios", "120.00", "fecha", "Gestión Fincas Levante SL", "B46123451")):
            db.session.add(RentalExpense(user_id=user.id, property_id=p.id, date=date(y, m, 1), category=cat,
                                         amount=Decimal(amount), allocation=alloc, provider_name=prov,
                                         provider_nif=nif))
    db.session.add(RentalExpense(user_id=user.id, property_id=p.id, date=date(year, 5, 14), category="reparacion",
                                 amount=Decimal("690"), allocation="integro", description="Cambio de termo eléctrico",
                                 provider_name="Fontanería Ruzafa"))
    db.session.add(RentalExpense(user_id=user.id, property_id=p.id, date=date(year - 1, 2, 15), category="formalizacion",
                                 amount=Decimal("450"), allocation="integro", description="Honorarios del contrato"))
    db.session.commit()


def _seed_finance(user, year: int) -> None:
    """Perfil RETA con cuotas pagadas y algunos gastos personales clasificados (uno sin clasificar)."""
    from .models import PersonalExpense, SocialSecurityPayment
    from .social.services import generate_year, get_profile, mark_paid

    if PersonalExpense.query.filter_by(user_id=user.id, concept="Compra semanal").first():
        return
    p = get_profile(user.id)
    p.start_date = date(year - 1, 9, 1)
    p.expected_monthly_income = Decimal("1800")
    p.direct_debit = p.register_as_expense = True
    db.session.commit()
    generate_year(user.id, year)
    today = date.today()
    for pay in SocialSecurityPayment.query.filter_by(user_id=user.id, year=year, kind="cuota"):
        if pay.due_date < today:
            mark_paid(user, pay)
    rows = [
        (1, 8, "Compra semanal", "Mercadona", "alimentacion", "84.30", "no_deducible", 0, "Gasto personal de alimentación.", "Claude"),
        (1, 15, "Gasolina", "Repsol", "vehiculo", "62.00", "no_deducible", 0, "El coche no está afecto en exclusiva a la actividad.", "Claude"),
        (2, 3, "Fibra y móvil", "Movistar", "telefono", "60.50", "actividad", 50, "Uso profesional del 50 % del móvil y la fibra.", "Claude"),
        (2, 20, "Cena de cumpleaños", "La Pepica", "restauracion", "96.00", "no_deducible", 0, "Comida personal, sin relación con la actividad.", "Grok"),
        (3, 2, "Donativo Cruz Roja", "Cruz Roja", "donativos", "60.00", "renta", 100, "Deducción del 80 % en la Renta (Ley 49/2002).", "Claude"),
        (3, 12, "Curso de Python", "Udemy", "educacion", "19.99", "actividad", 100, "Formación relacionada con la actividad.", "Claude"),
        (4, 5, "Farmacia", "Farmacia Ruzafa", "salud", "23.40", "no_deducible", 0, "Gasto personal.", "Grok"),
        (4, 22, "Zapatillas", "Decathlon", "ropa", "54.99", "no_deducible", 0, "Ropa de calle: no es ropa de trabajo.", "Grok"),
        (5, 10, "Supermercado", "Consum", "alimentacion", "71.25", "pendiente", 0, "", None),
    ]
    for m, d, concept, merchant, cat, amount, status, pct, reason, who in rows:
        db.session.add(PersonalExpense(
            user_id=user.id, date=date(year, m, d), amount=Decimal(amount), concept=concept, merchant=merchant,
            category=cat, payment_method="tarjeta", fiscal_status=status, deductible_pct=Decimal(pct),
            fiscal_reason=reason or None, classified_by=who, classified_at=datetime.now() if who else None))
    db.session.commit()
