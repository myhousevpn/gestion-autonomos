"""Flask CLI commands.

    flask init-db                 Crea las tablas (alternativa rápida a `flask db upgrade`)
    flask create-admin            Crea un usuario administrador de forma interactiva
    flask send-reminders          Envía avisos por e-mail de plazos próximos (tarea programada diaria)
    flask verifactu-send          Remite a la AEAT los registros Verifactu pendientes (tarea programada)
    flask seed-demo EMAIL         Carga datos de ejemplo en la cuenta indicada (solo para probar)
"""
from __future__ import annotations

import random
import smtplib
from datetime import date, timedelta
from decimal import Decimal
from email.message import EmailMessage

import click
from flask import current_app

from .extensions import db
from .models import Contact, Invoice, InvoiceLine, InvoiceSeries, TaxProfile, User, UserSettings


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Create all tables."""
        db.create_all()
        click.echo("Tablas creadas.")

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
        from .utils import period_label

        cfg = current_app.config
        if not cfg["MAIL_SERVER"]:
            click.echo("MAIL_SERVER no configurado: no se envían correos.")
            return
        sent = 0
        for s in UserSettings.query.filter_by(email_reminders=True).all():
            user = db.session.get(User, s.user_id)
            if not user or not user.is_active:
                continue
            profile = TaxProfile.query.filter_by(user_id=user.id).first()
            filings = filings_map(user.id)
            today = date.today()
            due = [d for d in upcoming(profile, today, s.reminder_days_before)
                   if deadline_status(d, filings, today) != "presentado" and
                   (d.end - today).days in {s.reminder_days_before, 3, 1, 0}]
            if not due:
                continue
            body = ["Hola " + user.name + ",", "", "Tienes estos plazos fiscales próximos:", ""]
            for d in due:
                body.append(f"• Modelo {d.model} ({period_label(d.period)} {d.fiscal_year}) — "
                            f"último día {d.end:%d/%m/%Y}. {MODELS[d.model].url}")
            body += ["", "Marca cada modelo como «Presentado» en la app cuando lo envíes.", "", "Gestión Autónomos"]
            msg = EmailMessage()
            msg["Subject"] = f"Recordatorio: {len(due)} modelo(s) de Hacienda por presentar"
            msg["From"] = cfg["MAIL_FROM"] or cfg["MAIL_USERNAME"]
            msg["To"] = user.email
            msg.set_content("\n".join(body))
            with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=30) as smtp:
                if cfg["MAIL_USE_TLS"]:
                    smtp.starttls()
                if cfg["MAIL_USERNAME"]:
                    smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                smtp.send_message(msg)
            sent += 1
        click.echo(f"Recordatorios enviados: {sent}")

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
                                           ("Estudio Creativo Sur S.L.", "B87654321", "ES", "Sevilla"),
                                           ("Digital GmbH", "DE123456789", "DE", "Berlín")]]
        suppliers = [Contact(user_id=user.id, kind="proveedor", name=n, nif=nif, country=c, is_eu_operator=c != "ES",
                             catastral_ref=cat, address="Calle Comercio 2", postal_code="28004" if c == "ES" else "D04",
                             property_address="Calle Mayor 1" if cat else None, property_city="Madrid" if cat else None,
                             property_postal_code="28013" if cat else None)
                     for n, nif, c, cat in [("Inmobiliaria Centro S.L.", "B11111111", "ES", "9872023VH5797S0001WX"),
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
        click.echo("Datos de ejemplo cargados.")
