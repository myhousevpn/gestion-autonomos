"""Herramientas MCP que solo existen en la instalación local (Claude Desktop en el ordenador del usuario).

No se registran en ``app.mcp.tools.TOOLS``: el MCP de la nube (POST /mcp) nunca las ofrece. Cada función recibe el
usuario de la instalación (``None`` si aún no hay cuenta) y los argumentos, como las de la app.
"""
from __future__ import annotations

import base64
import io
from datetime import date, datetime
from pathlib import Path

from app.mcp.tools import Tool, ToolError
from local import comun as c

LOCALES: dict[str, Tool] = {}

PANTALLAS = {
    "inicio": "main.index", "crear_cuenta": "auth.setup", "iniciar_sesion": "auth.login", "perfil": "bio.index",
    "facturas": "invoices.index", "presupuestos": "quotes.index", "contactos": "contacts.index",
    "documentos": "documents.index", "mis_gastos": "finance.index", "modelos": "fiscal.models_index",
    "calendario": "fiscal.calendar_view", "ayuda": "fiscal.help_page", "cuadro_de_mando": "dashboard.index",
    "contabilidad": "accounting.index", "inmuebles": "rentals.index", "seguridad_social": "social.index",
    "personal": "labor.index", "ajustes": "settings.index", "verifactu": "verifactu.index", "manual": "main.manual",
}


def _reg(name, title, desc, props, fn, required=(), write=False, destructive=False, open_world=False):
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    t = Tool(name, title, desc, schema, fn, write=write, destructive=destructive)
    t.open_world = open_world  # abre el navegador o toca ficheros del ordenador
    LOCALES[name] = t


def _necesita_cuenta(user):
    if user is None:
        raise ToolError("Todavía no hay ninguna cuenta. Pregunta al usuario su nombre y e-mail y llama a "
                        "'abrir_aplicacion' con pantalla='crear_cuenta'.")


# =================================================================================================================
# Instalación, web local y mantenimiento
# =================================================================================================================
def estado_instalacion(user, args):
    from app.models import TaxProfile
    from local import gestor

    est = gestor.estado()
    cuenta = {"existe": user is not None}
    perfil_ok = False
    if user is not None:
        p = TaxProfile.query.filter_by(user_id=user.id).first()
        perfil_ok = bool(p and p.perfil_revisado_at)
        cuenta.update(nombre=user.name, email=user.email, doble_factor_configurado=bool(user.totp_confirmed),
                      perfil_fiscal_completado=perfil_ok)
    if user is None:
        siguiente = ("Crear la cuenta: pregunta nombre y e-mail y llama a abrir_aplicacion(pantalla='crear_cuenta').")
    elif not perfil_ok:
        siguiente = "Completar el perfil fiscal con una entrevista (prompt 'empezar') y guardar_perfil_fiscal."
    elif est.get("actualizacion_disponible"):
        siguiente = "Hay una versión nueva: ofrece actualizar_aplicacion."
    else:
        siguiente = "Todo listo: revisa avisos_pendientes y panel_inicio."
    return {"cuenta": cuenta, "instalacion": est, "siguiente_paso": siguiente}


def abrir_aplicacion(user, args):
    from flask import url_for

    pantalla = args.get("pantalla") or ("crear_cuenta" if user is None else "inicio")
    if pantalla == "crear_cuenta" and user is not None:
        pantalla = "inicio"
    if args.get("ruta"):
        ruta = "/" + str(args["ruta"]).lstrip("/")
    else:
        kw = {}
        if pantalla == "crear_cuenta":
            kw = {k: v for k, v in (("nombre", args.get("nombre")), ("email", args.get("email"))) if v}
        ruta = url_for(PANTALLAS.get(pantalla, "main.index"), **kw)
    if not c.asegurar_servidor():
        raise ToolError(f"La web local no arranca. Revisa {c.ga_home() / 'logs' / 'servidor.log'} o pide al "
                        "usuario que ejecute «python local/gestor.py arrancar».")
    url = c.url_base() + ruta
    abierta = c.abrir_url(url)
    out = {"url": url, "abierta_en_el_navegador": abierta}
    if pantalla == "crear_cuenta":
        out["que_hace_el_usuario"] = [
            "Comprueba su nombre y e-mail y escribe una contraseña (12 caracteres, mayúsculas, minúsculas y números) "
            "dos veces. No debe escribirla en el chat.",
            "Pulsa «Crear mi cuenta» e inicia sesión con ese e-mail y contraseña.",
            "Escanea el QR con una app de autenticación (Google Authenticator, Microsoft Authenticator, Authy, "
            "1Password…), escribe el código de 6 cifras y guarda los códigos de recuperación.",
            "Vuelve a Claude y di «ya está».",
        ]
    return out


def actualizar_aplicacion(user, args):
    from local import gestor

    res = gestor.actualizar(solo_comprobar=bool(args.get("solo_comprobar")))
    if res.get("actualizada"):
        res["nota"] = ("La web local se reinicia sola con la versión nueva en unos segundos. Este servidor MCP también "
                       "se recarga" + (" (en Windows, cierra y abre Claude Desktop)." if c.ES_WINDOWS else "."))
        res["_reiniciar_servidor_mcp"] = not c.ES_WINDOWS
    return res


def configurar_avisos(user, args):
    cambios: dict = {}
    av = {}
    if "activados" in args:
        av["activados"] = bool(args["activados"])
    if "dias_antes" in args:
        av["dias_antes"] = int(args["dias_antes"])
    if "hora" in args:
        av["hora"] = int(args["hora"])
    if av:
        cambios["avisos"] = av
    if "actualizacion_automatica" in args:
        cambios["actualizacion_automatica"] = bool(args["actualizacion_automatica"])
    if "abrir_al_iniciar" in args:
        cambios["abrir_al_iniciar"] = bool(args["abrir_al_iniciar"])
    if args.get("carpeta_documentos"):
        cambios["carpeta_documentos"] = str(Path(args["carpeta_documentos"]).expanduser())
    cfg = c.guardar_config(cambios) if cambios else c.leer_config()
    return {"avisos": cfg["avisos"], "actualizacion_automatica": cfg["actualizacion_automatica"],
            "abrir_al_iniciar": cfg.get("abrir_al_iniciar", True),
            "carpeta_documentos": str(c.carpeta_documentos()),
            "como_funciona": "Cada día, a partir de la hora indicada (o al encender el ordenador si ya ha pasado), "
                             "salta una notificación del sistema con lo que vence en esos días (al pulsarla se abre la "
                             "app). Al abrir Claude, yo los reviso con 'avisos_pendientes' y te propongo hacerlo. Con "
                             "abrir_al_iniciar=true (por defecto) la web se abre sola en el navegador al encender el "
                             "ordenador."}


def avisos_pendientes(user, args):
    from local.avisos import calcular

    if user is None:
        return {"avisos": [], "mensaje": "Aún no hay cuenta: ofrece crearla (abrir_aplicacion, pantalla "
                                         "'crear_cuenta') y hacer la entrevista del perfil."}
    cfg = c.leer_config()
    dias = int(args.get("dias") or (cfg.get("avisos") or {}).get("dias_antes", 2))
    avisos = calcular(user, dias)
    est = c.leer_estado()
    out = {"dias_antes": dias, "avisos": avisos, "hoy": date.today().isoformat()}
    if est.get("actualizacion_disponible"):
        out["actualizacion_disponible"] = "Hay una versión nueva de Gestión Autónomos: ofrece actualizar_aplicacion."
    if not avisos:
        out["mensaje"] = f"Nada vence en los próximos {dias} días."
    else:
        out["como_proponerlo"] = ("Cuenta los avisos en una o dos frases y pregunta si quiere que lo hagas tú (buscar y "
                                  "subir los gastos que falten, preparar el modelo y acompañarle en la Sede).")
    return out


def comparar_modelos(user, args):
    _necesita_cuenta(user)
    from app.bio.routes import get_profile
    from app.fiscal import obligations as ob

    p = get_profile(user.id)
    data = ob.as_dict(p)
    norm = lambda s: str(s).upper().replace("MODELO", "").replace(" ", "").strip()  # noqa: E731
    dichos = {norm(m) for m in args.get("modelos_que_crees") or [] if str(m).strip()}
    obligaciones = data["obligaciones"]
    aplican = {norm(o["modelo"]): o for o in obligaciones if o["aplica"]}
    no_aplican = {norm(o["modelo"]): o for o in obligaciones if not o["aplica"]}
    coinciden = sorted(dichos & set(aplican))
    te_faltan = [{"modelo": aplican[m]["modelo"], "nombre": aplican[m]["nombre"], "por_que": aplican[m]["motivo"]}
                 for m in sorted(set(aplican) - dichos)]
    sobran = []
    for m in sorted(dichos - set(aplican)):
        o = no_aplican.get(m)
        sobran.append({"modelo": m, "nombre": o["nombre"] if o else "",
                       "por_que_no": o["motivo"] if o else "No aparece entre las obligaciones de tu perfil: puede "
                                                            "que falte algún dato (pregúntalo) o que no te toque."})
    return {"perfil_completado": bool(p.perfil_revisado_at), "resumen_del_perfil": data["resumen"],
            "coinciden": coinciden, "te_tocan_y_no_los_dijiste": te_faltan, "dijiste_pero_no_te_tocan": sobran,
            "avisos_del_perfil": data["avisos"],
            "como_explicarlo": "Explica cada diferencia en una frase sencilla. Si alguna no le cuadra al usuario, "
                               "puede que falte o sobre un dato del perfil: pregúntalo y corrige con "
                               "guardar_perfil_fiscal."}


def copia_de_seguridad(user, args):
    from local import gestor

    destino = c.carpeta_documentos() / "Copias de seguridad"
    destino.mkdir(parents=True, exist_ok=True)
    r = gestor._flask("db-backup", "--dir", str(destino), timeout=600)
    if r.returncode != 0:
        raise ToolError("No se pudo hacer la copia: " + (r.stderr or r.stdout).strip()[-400:])
    copias = sorted(destino.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
    return {"carpeta": str(destino), "ultima_copia": str(copias[0]) if copias else None, "salida": r.stdout.strip(),
            "nota": "La copia es de la base de datos. Los documentos (PDF y fotos) están en "
                    f"{c.APP_DIR / 'instance' / 'uploads'}: 'exportar_todos_mis_datos' los incluye todos."}


def exportar_todos_mis_datos(user, args):
    _necesita_cuenta(user)
    from app.account_data import export_zip
    from app.security import audit
    from local.mcp_local import guardar_bytes

    path = guardar_bytes(export_zip(user), f"mis-datos-{datetime.now():%Y%m%d-%H%M}.zip", "Exportaciones")
    audit("data_export", "Exportación completa de datos (Claude Desktop, instalación local)", user.id)
    if args.get("abrir_carpeta", True):
        c.abrir_carpeta(path.parent)
    return {"ruta_local": str(path), "tamano_bytes": path.stat().st_size}


def restablecer_2fa(user, args):
    _necesita_cuenta(user)
    if args.get("confirmacion") != "RESTABLECER":
        raise ToolError("Pregunta al usuario si quiere restablecer el doble factor (tendrá que escanear un QR nuevo "
                        "al entrar en la web) y, con su «sí», llama con confirmacion='RESTABLECER'.")
    from app.models import RecoveryCode
    from app.security import audit

    user.totp_secret_enc = None
    user.totp_confirmed = False
    user.totp_last_counter = None
    RecoveryCode.query.filter_by(user_id=user.id).delete()
    user.revoke_sessions()
    audit("user_reset_2fa", "Restablecido desde Claude Desktop (instalación local)", user.id)
    return {"ok": True, "siguiente": "Al iniciar sesión en la web local le aparecerá un QR nuevo para configurarlo."}


# =================================================================================================================
# Ficheros y navegador del ordenador
# =================================================================================================================
def buscar_archivos(user, args):
    from local.mcp_local import EXT_FICHEROS, resolver_ruta

    carpetas = [resolver_ruta(args["carpeta"])] if args.get("carpeta") else \
        [c.carpetas_de_usuario()[k] for k in ("descargas", "escritorio", "documentos")]
    exts = {("." + e.lower().lstrip(".")) for e in args.get("extensiones") or []} or {".pdf", ".png", ".jpg",
                                                                                       ".jpeg", ".webp"}
    exts &= EXT_FICHEROS
    desde = datetime.fromisoformat(args["desde"]).timestamp() if args.get("desde") else 0
    texto = (args.get("texto") or "").lower()
    limite = min(int(args.get("limite") or 50), 300)
    recursivo = bool(args.get("subcarpetas", False))
    encontrados = []
    for carpeta in carpetas:
        if not carpeta.is_dir():
            continue
        it = carpeta.rglob("*") if recursivo else carpeta.iterdir()
        try:
            for p in it:
                if len(encontrados) > 5000:
                    break
                try:
                    if not p.is_file() or p.suffix.lower() not in exts or p.name.startswith("."):
                        continue
                    st = p.stat()
                except OSError:
                    continue
                if st.st_mtime < desde or (texto and texto not in p.name.lower()):
                    continue
                encontrados.append((st.st_mtime, p, st.st_size))
        except OSError:
            continue
    encontrados.sort(reverse=True)
    return {"carpetas": [str(x) for x in carpetas], "total": len(encontrados),
            "archivos": [{"ruta": str(p), "nombre": p.name, "tamano_kb": round(size / 1024, 1),
                          "modificado": datetime.fromtimestamp(m).isoformat(timespec="minutes")}
                         for m, p, size in encontrados[:limite]],
            "siguiente": "Lee cada factura con 'leer_archivo' y regístrala pasando 'ruta_archivo'."}


# =================================================================================================================
# Certificado electrónico para Verifactu
# =================================================================================================================
EXT_CERTIFICADO = {".pfx", ".p12"}


def _buscar_certificados() -> list[dict]:
    """Ficheros .pfx/.p12 en Descargas, Escritorio y Documentos (sin abrirlos: solo nombre y fecha)."""
    vistos = []
    for clave in ("descargas", "escritorio", "documentos"):
        carpeta = c.carpetas_de_usuario().get(clave)
        if not carpeta or not carpeta.is_dir():
            continue
        try:
            for p in carpeta.rglob("*"):
                if len(vistos) >= 20:
                    break
                try:
                    if p.suffix.lower() in EXT_CERTIFICADO and p.is_file() and len(p.relative_to(carpeta).parts) <= 3:
                        vistos.append({"ruta": str(p), "modificado": datetime.fromtimestamp(
                            p.stat().st_mtime).isoformat(timespec="minutes")})
                except (OSError, ValueError):
                    continue
        except OSError:
            continue
    return vistos


def certificado_verifactu(user, args):
    from flask import url_for

    from app.models import TaxProfile, UserSettings
    from app.verifactu import certificado
    from app.verifactu.service import production_blockers

    _necesita_cuenta(user)
    accion = args.get("accion") or "estado"
    perfil = TaxProfile.query.filter_by(user_id=user.id).first()
    ajustes = UserSettings.query.filter_by(user_id=user.id).first()
    if accion == "quitar":
        if args.get("confirmacion") != "QUITAR":
            raise ToolError("Pregunta al usuario si quiere quitar el certificado de este ordenador (los registros "
                            "Verifactu dejarán de remitirse a la AEAT) y, si dice que sí, repite con "
                            "confirmacion='QUITAR'.")
        from app.extensions import db
        from app.security import audit

        hecho = certificado.quitar()
        if hecho:
            audit("verifactu_certificate", "Certificado quitado (desde Claude)", user_id=user.id)
            db.session.commit()
        out = {"quitado": hecho}
        if ajustes and ajustes.verifactu_enabled and ajustes.verifactu_environment == "produccion":
            out["aviso"] = ("Verifactu está en producción: hasta que subas otro certificado las facturas se siguen "
                            "registrando, pero no se remiten a la AEAT. Súbelo cuanto antes.")
        return out

    estado = certificado.estado(perfil.nif if perfil else None)
    out = {"certificado": estado, "verifactu": {
        "activado": bool(ajustes and ajustes.verifactu_enabled),
        "entorno": ajustes.verifactu_environment if ajustes and ajustes.verifactu_enabled else None,
        "falta_para_produccion": production_blockers()}}
    if accion == "configurar":
        if not c.asegurar_servidor():
            raise ToolError("La web local no arranca: revisa los registros o pide al usuario que reinicie el "
                            "ordenador.")
        url = c.url_base() + url_for("verifactu.certificate")
        out.update(url=url, abierta_en_el_navegador=c.abrir_url(url), ficheros_encontrados=_buscar_certificados(),
                   que_hace_el_usuario=[
                       "En la página que se ha abierto (si pide iniciar sesión, que lo haga), pulsa «Elegir "
                       "archivo» y selecciona su certificado .pfx o .p12.",
                       "Escribe la contraseña del fichero EN ESA PÁGINA, nunca en el chat, y pulsa «Comprobar y "
                       "guardar». La contraseña no se guarda.",
                       "Si no tiene el fichero: lo exporta desde Windows (Administrar certificados de usuario → "
                       "Exportar, con la clave privada), Firefox (Ver certificados → Hacer copia) o el Llavero del "
                       "Mac (Exportar como .p12). Si no tiene certificado, lo pide en la FNMT (sede.fnmt.gob.es).",
                       "Cuando diga que ya está, vuelve a llamar a esta herramienta (accion='estado') para "
                       "comprobarlo."],
                   importante="No pidas ni aceptes la contraseña del certificado en la conversación. Si el usuario la "
                              "escribe, dile que no hace falta y que la cambie si la comparte con alguien.")
    return out


def ruta_protegida(path: Path) -> bool:
    """Ficheros con secretos de la app que Claude no debe leer nunca: claves (.env), token de GitHub, el certificado
    electrónico y su clave privada, y la base de datos."""
    try:
        real = path.resolve()
    except OSError:
        return True
    secretos = [c.ga_home() / "credenciales.json", c.APP_DIR / "instance"]
    try:
        from flask import current_app, has_app_context

        if has_app_context():
            secretos.append(Path(current_app.instance_path))
    except ImportError:
        pass
    import sys

    # En Windows y macOS el sistema de ficheros no distingue mayúsculas: «INSTANCE» es la misma carpeta.
    def clave(p: Path) -> tuple[str, ...]:
        return tuple(x.casefold() for x in p.parts) if sys.platform in {"win32", "darwin"} else p.parts

    if real.name.lower().startswith(".env") and clave(real.parent) == clave(c.APP_DIR.resolve()):
        return True
    r = clave(real)
    for s in secretos:
        try:
            k = clave(s.resolve())
        except OSError:
            continue
        if r[:len(k)] == k:
            return True
    return False


def leer_archivo(user, args):
    from local.mcp_local import resolver_ruta

    path = resolver_ruta(args["ruta"])
    if not path.is_file():
        raise ToolError(f"No encuentro el fichero {path}.")
    if ruta_protegida(path):
        raise ToolError("Ese fichero guarda datos protegidos de la app (claves, certificado o base de datos): no se "
                        "puede leer desde aquí.")
    ext = path.suffix.lower()
    info = {"ruta": str(path), "nombre": path.name, "tamano_kb": round(path.stat().st_size / 1024, 1)}
    if ext == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(str(path))
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"No se puede leer el PDF: {exc}") from None
        n = min(len(reader.pages), int(args.get("paginas_max") or 5))
        texto = "\n\n".join((reader.pages[i].extract_text() or "") for i in range(n)).strip()
        info.update(paginas=len(reader.pages), texto=texto[:60000])
        if len(texto) < 20:
            info["aviso"] = ("El PDF no tiene texto (es una imagen escaneada). Pide al usuario los datos o una foto, "
                             "o ábrelo con 'abrir_en_el_ordenador' para que te los diga.")
        return info
    if ext in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".heic"}:
        from PIL import Image

        try:
            im = Image.open(path)
            im.thumbnail((1600, 1600))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=85)
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"No se puede abrir la imagen: {exc}") from None
        info["_contenido"] = [{"type": "image", "data": base64.b64encode(buf.getvalue()).decode(),
                               "mimeType": "image/jpeg"}]
        return info
    if ext in {".txt", ".csv", ".xml", ".json"}:
        info["texto"] = path.read_text(encoding="utf-8", errors="replace")[:60000]
        return info
    if ext in {".xlsx"}:
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        hojas = {}
        for ws in wb.worksheets[:5]:
            hojas[ws.title] = [[("" if v is None else str(v)) for v in row]
                               for row in ws.iter_rows(max_row=300, values_only=True)]
        info["hojas"] = hojas
        return info
    raise ToolError("Formato no soportado: PDF, imágenes, txt, csv, xml, json o xlsx.")


def abrir_en_el_ordenador(user, args):
    from local.mcp_local import resolver_ruta

    if args.get("url"):
        url = str(args["url"]).strip()
        if not url_permitida(url):
            raise ToolError("Solo abro enlaces https:// o de la web local (http://127.0.0.1).")
        return {"url": url, "abierto": c.abrir_url(url)}
    path = resolver_ruta(args.get("ruta") or "gestion_autonomos")
    if not path.exists():
        if path == c.carpeta_documentos():
            path.mkdir(parents=True, exist_ok=True)
        else:
            raise ToolError(f"No existe {path}.")
    path = path.resolve()        # sin «..» ni enlaces: se comprueba lo que de verdad se va a abrir
    if path.is_dir():
        if path.suffix.lower() in PAQUETES_EJECUTABLES:
            raise ToolError("Eso es una aplicación, no una carpeta: no la abro.")
    elif path.suffix.lower() not in EXT_ABRIBLES:
        raise ToolError("Solo abro carpetas y documentos (PDF, imágenes, hojas de cálculo, texto, ZIP…), nunca "
                        "programas ni accesos directos.")
    return {"ruta": str(path), "abierto": c.abrir_carpeta(path)}


# Lo que se abre con su aplicación: documentos, nunca nada que se ejecute (exe, bat, lnk, app, command, html…).
EXT_ABRIBLES = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".tif", ".tiff", ".csv", ".txt", ".xml",
                ".json", ".xlsx", ".xls", ".ods", ".doc", ".docx", ".odt", ".zip", ".db"}
PAQUETES_EJECUTABLES = {".app", ".bundle", ".pkg", ".mpkg", ".workflow", ".action", ".prefpane", ".command"}


def url_permitida(url: str) -> bool:
    """https:// a cualquier sitio, o http solo a la web local (sin usuario@ ni dominios que empiecen igual)."""
    from urllib.parse import urlsplit

    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
    except ValueError:
        return False
    if u.username is not None or u.password is not None or not host:
        return False
    if u.scheme == "https":
        return True
    return u.scheme == "http" and host in {"127.0.0.1", "localhost"}


def preparar_presentacion_aeat(user, args):
    _necesita_cuenta(user)
    from app.mcp.aeat_tools import guia_presentacion_aeat
    from local.mcp_local import guardar_ficheros

    g = guia_presentacion_aeat(user, {k: args[k] for k in ("modelo", "ejercicio", "periodo", "datos_adicionales")
                                      if k in args} | {"incluir_fichero": True})
    sub = f"AEAT/{args['ejercicio']} {args['periodo']}"
    g = guardar_ficheros(g, sub)
    if isinstance(g.get("fichero"), dict) and isinstance(g["fichero"].get("base64"), dict):
        g["fichero"]["ruta_local"] = g["fichero"].pop("base64").get("ruta_local")
    fichero = (g.get("fichero") or {}).get("ruta_local")
    if fichero:
        g["fichero"]["donde_esta"] = (f"Guardado en {fichero}. En la Sede, al pulsar «Importar» (o «Leer fichero»), "
                                      "el usuario lo elige en esa carpeta.")
        if args.get("abrir_carpeta", True):
            c.abrir_carpeta(Path(fichero).parent)
    if args.get("abrir_sede") and g.get("pagina_oficial"):
        g["sede_abierta_en_el_navegador"] = c.abrir_url(g["pagina_oficial"])
    g["formas_de_hacerlo"] = {
        "guiada": "Con el permiso del usuario abre la Sede (abrir_sede=true). Él inicia sesión con Cl@ve, "
                  "certificado o DNIe y tú le dices paso a paso dónde hacer clic, qué fichero elegir y qué casillas "
                  "comprobar (las de 'casillas_a_comprobar').",
        "con_tu_navegador": "Si controlas un navegador (Claude in Chrome), hazlo tú en el del usuario: él inicia "
                            "sesión y tú importas, validas y le enseñas el resumen. Sigue 'reglas' sin excepción.",
        "al_terminar": "Pide al usuario que descargue el justificante (PDF) y regístralo con marcar_modelo_presentado "
                       "pasando 'ruta_archivo' y el CSV.",
    }
    return g


# =================================================================================================================
# Registro
# =================================================================================================================
_FECHA = {"type": "string", "format": "date", "description": "AAAA-MM-DD"}

_reg("estado_instalacion", "Estado de la instalación en este ordenador",
     "Cuenta (si existe, 2FA, perfil completado), versión instalada, si hay actualización, web local, arranque "
     "automático, avisos y carpetas. Dice cuál es el siguiente paso. Llámala al empezar si no sabes en qué punto está "
     "el usuario.", {}, estado_instalacion)
_reg("abrir_aplicacion", "Abrir la web local en el navegador",
     "Abre Gestión Autónomos (http://127.0.0.1) en el navegador del usuario, arrancándola si hace falta. Con "
     "pantalla='crear_cuenta' abre el alta con el nombre y el e-mail ya escritos: el usuario solo pone su contraseña "
     "y configura el 2FA.",
     {"pantalla": {"type": "string", "enum": list(PANTALLAS)}, "ruta": {"type": "string",
                                                                        "description": "Ruta concreta, p. ej. /modelos"},
      "nombre": {"type": "string"}, "email": {"type": "string"}}, abrir_aplicacion, write=True, open_world=True)
_reg("actualizar_aplicacion", "Actualizar la aplicación desde GitHub",
     "Comprueba si hay una versión nueva en GitHub y la instala (copia de seguridad previa, dependencias y base de "
     "datos; si algo falla vuelve a la anterior). Con solo_comprobar=true solo mira. Ya se hace sola al encender el "
     "ordenador y cada 24 horas.", {"solo_comprobar": {"type": "boolean"}}, actualizar_aplicacion, write=True,
     open_world=True)
_reg("configurar_avisos", "Configurar los avisos de plazos y las actualizaciones",
     "Cuántos días antes avisar de un plazo (2 por defecto), a qué hora (9 por defecto), si están activados, si la "
     "app se actualiza sola, si la web se abre sola en el navegador al encender el ordenador (abrir_al_iniciar, sí "
     "por defecto) y en qué carpeta guardar los ficheros.",
     {"activados": {"type": "boolean"}, "dias_antes": {"type": "integer", "minimum": 0, "maximum": 30},
      "hora": {"type": "integer", "minimum": 0, "maximum": 23}, "actualizacion_automatica": {"type": "boolean"},
      "abrir_al_iniciar": {"type": "boolean"}, "carpeta_documentos": {"type": "string"}}, configurar_avisos, write=True)
_reg("certificado_verifactu", "Certificado electrónico para Verifactu",
     "Estado del certificado con el que se remiten los registros Verifactu a la AEAT (titular, NIF, caducidad, si "
     "encaja con tu NIF) y qué falta para el entorno de producción. accion='configurar' abre la página de la web "
     "local donde el usuario sube su .pfx/.p12 y escribe la contraseña (nunca en el chat); accion='quitar' (con "
     "confirmacion='QUITAR') lo borra de este ordenador.",
     {"accion": {"type": "string", "enum": ["estado", "configurar", "quitar"]},
      "confirmacion": {"type": "string"}}, certificado_verifactu, write=True, open_world=True)
_reg("avisos_pendientes", "Avisos: lo que vence en los próximos días",
     "Modelos que vencen en los próximos días (los configurados, 2 por defecto) o que han vencido sin presentar, y "
     "tareas urgentes, cada uno con la propuesta para el usuario y las herramientas para resolverlo. Llámala al "
     "empezar cada conversación.", {"dias": {"type": "integer", "minimum": 0, "maximum": 60}}, avisos_pendientes)
_reg("comparar_modelos", "Comparar los modelos que el usuario cree que le tocan con los de su perfil",
     "Tras la entrevista y guardar_perfil_fiscal: compara la lista de modelos que el usuario cree que tiene que "
     "presentar con los que le tocan según su perfil, con el motivo de cada diferencia.",
     {"modelos_que_crees": {"type": "array", "items": {"type": "string"}, "description": "p. ej. ['303', '130']"}},
     comparar_modelos, required=["modelos_que_crees"])
_reg("copia_de_seguridad", "Hacer una copia de seguridad",
     "Copia de la base de datos en la carpeta «Copias de seguridad» de Gestión Autónomos.", {}, copia_de_seguridad,
     write=True)
_reg("exportar_todos_mis_datos", "Exportar todos mis datos (ZIP)",
     "ZIP con todos los datos, documentos y libros registro del usuario, guardado en su carpeta de Gestión Autónomos.",
     {"abrir_carpeta": {"type": "boolean"}}, exportar_todos_mis_datos, write=True)
_reg("restablecer_2fa", "Restablecer el doble factor (2FA)",
     "Si el usuario ha perdido el móvil o la app de autenticación: borra su 2FA para que configure uno nuevo al entrar "
     "en la web. Pide confirmación y llama con confirmacion='RESTABLECER'.",
     {"confirmacion": {"type": "string"}}, restablecer_2fa, required=["confirmacion"], write=True, destructive=True)
_reg("buscar_archivos", "Buscar facturas y documentos en el ordenador",
     "Lista PDF e imágenes (o las extensiones que digas) de Descargas, Escritorio y Documentos, o de la carpeta que "
     "indiques (alias: descargas, escritorio, documentos, gestion_autonomos, o una ruta), los más recientes primero.",
     {"carpeta": {"type": "string"}, "desde": _FECHA, "texto": {"type": "string", "description": "Parte del nombre"},
      "extensiones": {"type": "array", "items": {"type": "string"}}, "subcarpetas": {"type": "boolean"},
      "limite": {"type": "integer", "minimum": 1, "maximum": 300}}, buscar_archivos, open_world=True)
_reg("leer_archivo", "Leer un fichero del ordenador",
     "Devuelve el texto de un PDF, la imagen de un ticket o foto (para que la veas), o el contenido de un txt, csv, "
     "xml, json o xlsx. Úsalo para sacar los datos de una factura antes de registrarla.",
     {"ruta": {"type": "string"}, "paginas_max": {"type": "integer", "minimum": 1, "maximum": 50}}, leer_archivo,
     required=["ruta"], open_world=True)
_reg("abrir_en_el_ordenador", "Abrir un fichero, una carpeta o un enlace",
     "Abre un fichero o carpeta con su aplicación (ruta o alias: descargas, escritorio, documentos, "
     "gestion_autonomos) o un enlace https en el navegador del usuario (p. ej. la Sede de la AEAT).",
     {"ruta": {"type": "string"}, "url": {"type": "string"}}, abrir_en_el_ordenador, write=True, open_world=True)
_reg("preparar_presentacion_aeat", "Preparar la presentación de un modelo en la Sede de la AEAT",
     "Igual que guia_presentacion_aeat pero en este ordenador: guarda el fichero oficial en la carpeta de Gestión "
     "Autónomos (y la abre), y con abrir_sede=true abre la página de la Sede en el navegador del usuario (pídele "
     "permiso antes). Incluye las dos formas de hacerlo: guiada o con tu navegador.",
     {"modelo": {"type": "string"}, "ejercicio": {"type": "integer"},
      "periodo": {"type": "string", "description": "1T-4T, 0A (anual), 1P-3P (202), AL/MO/BA (036)"},
      "abrir_sede": {"type": "boolean"}, "abrir_carpeta": {"type": "boolean"},
      "datos_adicionales": {"type": "object"}}, preparar_presentacion_aeat,
     required=["modelo", "ejercicio", "periodo"], write=True, open_world=True)
