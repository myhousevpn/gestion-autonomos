"""Trámites explicados muy fácil, cada uno con el enlace oficial donde se hace.

``for_profile`` convierte las obligaciones del perfil (``obligations.py``) en tarjetas: qué es (una frase), cuándo,
pasos numerados, botón «Ir a hacerlo» con la web oficial y, si se puede, el atajo dentro de la app.

Enlaces oficiales: Sede electrónica de la AEAT (fichas de cada modelo), Import@ss y Sistema RED de la Seguridad
Social, Colegio de Registradores (Registro online, Legalia 2 y Depósito digital D2), FNMT (certificados), Cl@ve y
DEHú (notificaciones electrónicas).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .catalog import MODELS
from .obligations import obligations

AEAT = "https://sede.agenciatributaria.gob.es/"
IMPORTASS = "https://portal.seg-social.gob.es/wps/portal/importass/importass"
SEG_SOCIAL = "https://portal.seg-social.gob.es/"
SISTEMA_RED = "https://sede.seg-social.gob.es/wps/portal/sede/sede/EmpresasyProfesionales/red"
REGISTRADORES = "https://www.registradores.org/"
REGISTRADORES_DESCARGAS = "https://www.registradores.org/documentacion-y-descargas/manuales-y-descargas"
FNMT = "https://www.sede.fnmt.gob.es/certificados/persona-fisica"
FNMT_EMPRESA = "https://www.sede.fnmt.gob.es/certificados/certificado-de-representante"
CLAVE = "https://clave.gob.es/"
DEHU = "https://dehu.redsara.es/"
IAE_840 = AEAT + "Sede/procedimientoini/G302.shtml"
RENTA = AEAT + "Sede/Renta.html"

AEAT_STEPS = ["Entra en la web de Hacienda con tu certificado digital o Cl@ve.",
              "Rellena el modelo con las cifras de la app (o importa el fichero que te descarga).",
              "Pulsa «Firmar y enviar» y guarda el justificante en PDF.",
              "Vuelve a la app y márcalo como presentado: así se apunta el pago.",
              "¿Prefieres que lo haga tu asistente de IA? En la página del modelo, pestaña «Con mi asistente de IA»: "
              "lo hace en tu navegador y no envía nada sin tu OK."]


@dataclass(frozen=True)
class Tramite:
    code: str
    icon: str
    title: str
    what: str
    steps: list = field(default_factory=list)
    url: str = ""
    where: str = ""
    button: str = "Ir a hacerlo"
    app: tuple | None = None  # (endpoint, kwargs, texto)
    needs: str = ""
    tone: str = "primary"


# Frases cortas para cada modelo (lo que es, en una frase)
SIMPLE = {
    "036": "Le dices a Hacienda quién eres, a qué te dedicas y qué impuestos te tocan. Y avisas de cada cambio.",
    "303": "Cada trimestre pagas a Hacienda el IVA que has cobrado menos el IVA que has pagado.",
    "390": "En enero haces un resumen de todo el IVA del año.",
    "130": "Cada trimestre adelantas a Hacienda el 20 % de lo que has ganado (ingresos menos gastos).",
    "131": "Cada trimestre adelantas una parte del IRPF calculada con los módulos.",
    "100": "Una vez al año (de abril a junio) haces la declaración de la Renta.",
    "111": "Ingresas lo que has quitado de la factura de profesionales o de la nómina de tus trabajadores.",
    "190": "En enero haces la lista de a quién le quitaste retenciones del 111 durante el año.",
    "115": "Ingresas lo que has quitado del recibo del alquiler de tu local.",
    "180": "En enero haces la lista del alquiler del local y lo que retuviste.",
    "347": "En febrero cuentas a Hacienda con quién hiciste más de 3.005,06 € en el año.",
    "349": "Cuentas a Hacienda lo que vendes o compras a empresas de otros países de la UE.",
    "200": "Una vez al año (en julio) la sociedad paga el impuesto sobre sus beneficios.",
    "202": "En abril, octubre y diciembre la sociedad adelanta parte del Impuesto sobre Sociedades.",
    "123": "Ingresas el 19 % que has quitado de los dividendos o intereses que pagas a socios.",
    "193": "En enero haces la lista de dividendos e intereses pagados y lo que retuviste.",
    "184": "En enero la comunidad de bienes cuenta lo que ha ganado y cuánto le toca a cada comunero.",
    "232": "En noviembre cuentas las operaciones grandes con socios, administradores o el grupo.",
}

SPECIAL: dict[str, Tramite] = {
    "RETA": Tramite("RETA", "shield-plus", "Cuota de autónomos",
                    "Cada mes pagas a la Seguridad Social para tener médico, baja y jubilación.",
                    ["Date de alta en Import@ss antes de empezar a trabajar.",
                     "Elige tu tramo según lo que esperas ganar (lo puedes cambiar 6 veces al año).",
                     "El banco te cobra la cuota el último día de cada mes.",
                     "Apunta cada cargo en la app (Seguridad Social) para tenerlo como gasto."],
                    IMPORTASS, "Import@ss (Seguridad Social)", "Ir a Import@ss",
                    ("social.index", {}, "Ver mis cuotas"), "Certificado digital, Cl@ve o DNI electrónico.",
                    "success"),
    "SS": Tramite("SS", "people", "Seguros sociales de los trabajadores",
                  "Cada mes la empresa paga a la Seguridad Social por sus trabajadores.",
                  ["Inscríbete como empresa y da de alta a cada trabajador antes de que empiece.",
                   "Cada mes envía la liquidación por el Sistema RED (o lo hace tu gestoría).",
                   "Paga el cargo y apúntalo en la contabilidad con la plantilla «Pago los seguros sociales»."],
                  SISTEMA_RED, "Sistema RED (Seguridad Social)", "Ir al Sistema RED",
                  ("accounting.new_entry", {"plantilla": "nomina"}, "Apuntar una nómina"),
                  "Autorización RED y certificado digital de la empresa.", "success"),
    "LIBROS": Tramite("LIBROS", "journal-bookmark", "Legalizar los libros",
                      "El Registro Mercantil pone su «sello» a tus libros (diario, inventarios y cuentas anuales, "
                      "actas y socios) para que valgan legalmente.",
                      ["Descarga de la app el libro diario y el balance y pérdidas y ganancias en PDF.",
                       "Descarga el programa gratuito Legalia 2 de la web de los Registradores.",
                       "Mete en Legalia los PDF, fírmalos y envíalos al Registro Mercantil de tu provincia.",
                       "Hazlo antes del 30 de abril (4 meses tras el cierre)."],
                      REGISTRADORES_DESCARGAS, "Colegio de Registradores (Legalia 2)", "Descargar Legalia 2",
                      ("accounting.entries", {}, "Descargar el libro diario"),
                      "Certificado digital y estar dado de alta en registradores.org.", "info"),
    "CUENTAS": Tramite("CUENTAS", "folder-check", "Cuentas anuales: aprobar y depositar",
                       "Una vez al año el administrador prepara las cuentas, los socios las aprueban y se "
                       "guardan en el Registro Mercantil para que cualquiera pueda verlas.",
                       ["Antes del 31 de marzo: el administrador firma las cuentas (balance, pérdidas y ganancias y "
                        "memoria). Sácalas de la app (Contabilidad → Balance).",
                        "Antes del 30 de junio: la junta de socios las aprueba.",
                        "Prepara el depósito con el programa gratuito D2 de los Registradores (incluye la "
                        "declaración de titularidad real).",
                        "Antes del 30 de julio: envíalo por «Registro online» en registradores.org."],
                       REGISTRADORES, "Registro online (registradores.org)", "Ir al Registro Mercantil",
                       ("accounting.balance", {}, "Ver mi balance"),
                       "Certificado digital del administrador.", "info"),
    "IAE": Tramite("IAE", "shop", "Impuesto sobre Actividades Económicas",
                   "Si facturas 1 millón de euros o más, pagas cada año un impuesto al ayuntamiento por tener "
                   "actividad.", ["Presenta el modelo 840 de alta en la Sede de Hacienda.",
                                  "Paga el recibo que te manda el ayuntamiento o la Agencia Tributaria."],
                   IAE_840, "Sede de la AEAT (modelo 840)", "Ir al modelo 840", None,
                   "Certificado digital.", "warning"),
}

BEFORE = {
    "persona": [
        Tramite("CERT", "key", "Tu llave digital: certificado o Cl@ve",
                "Para hacer trámites por internet necesitas demostrar quién eres. Es como la llave de tu casa.",
                ["Pide el certificado digital gratis en la FNMT (o usa el DNI electrónico).",
                 "O regístrate en Cl@ve: te llega un código al móvil cada vez que entras.",
                 "Guarda bien tu certificado: sirve para Hacienda, la Seguridad Social y el Registro."],
                FNMT, "FNMT (certificado digital)", "Pedir el certificado", None, "", "secondary"),
    ],
    "empresa": [
        Tramite("CERT", "key", "La llave digital de la empresa",
                "La sociedad necesita su propio certificado para hacer trámites por internet.",
                ["Si eres administrador único o solidario, pide el «certificado de administrador único o "
                 "solidario»; si no, el de representante de persona jurídica.",
                 "Rellena la solicitud en la web de la FNMT y acredítate (en la AEAT o en una oficina).",
                 "Descárgalo y guárdalo: sirve para Hacienda, la Seguridad Social y el Registro Mercantil."],
                FNMT_EMPRESA, "FNMT (certificado de representante)", "Pedir el certificado", None, "", "secondary"),
        Tramite("DEHU", "envelope-paper", "Mira el buzón de notificaciones",
                "Las sociedades reciben las cartas de Hacienda y de otras administraciones por internet, no en papel. "
                "Si no las abres, cuentan como recibidas a los 10 días.",
                ["Entra en la DEHú con el certificado de la empresa.",
                 "Activa los avisos por correo electrónico.",
                 "Míralo al menos una vez por semana."],
                DEHU, "DEHú (Dirección Electrónica Habilitada única)", "Ir al buzón", None, "", "danger"),
    ],
}


def _model_card(o) -> Tramite:
    m = MODELS.get(o.code)
    url = m.url if m else AEAT
    app = ("fiscal.model_detail", {"code": o.code}, "Ver el borrador en la app") if m else None
    steps = list(AEAT_STEPS)
    if o.code == "100":
        steps = ["Entra en Renta WEB con Cl@ve, certificado o el número de referencia.",
                 "Revisa el borrador y añade tu actividad con los libros registro que descargas de la app.",
                 "Presenta y guarda el justificante."]
        url = RENTA
    if o.code == "036":
        steps = ["Entra en la Sede de Hacienda con tu certificado.",
                 "Elige «Modelo 036» y marca lo que das de alta o cambias.",
                 "Firma y guarda el justificante. Tienes un mes para comunicar cada cambio."]
    if o.code in {"190", "180", "347", "349", "193"}:
        steps = ["Descarga el fichero desde la app (en los que lo tienen) o ten a mano la lista.",
                 "Entra en la Sede de Hacienda con tu certificado y elige «Presentación mediante fichero» o el "
                 "formulario.", "Envíalo y guarda el justificante. Márcalo como presentado en la app."]
    if o.code == "184":
        steps = ["Revisa en la app los comuneros, sus porcentajes y las rentas del año.",
                 "Entra en la Sede de Hacienda con el certificado de la entidad o de su representante.",
                 "Copia las rentas y la parte de cada comunero, envíalo y guarda el justificante.",
                 "En febrero, entrega a cada comunero sus cifras por escrito."]
    if o.code == "200":
        steps = ["Cierra la contabilidad del año en la app (Contabilidad → Cierre).",
                 "Entra en Sociedades WEB con el certificado de la empresa.",
                 "Copia el balance, la cuenta de pérdidas y ganancias y la liquidación (la app te da las casillas).",
                 "Presenta, paga (o domicilia hasta el día 22) y márcalo como presentado."]
    return Tramite(o.code, (m.icon if m else "file-earmark-text"), f"Modelo {o.code} · {o.name}",
                   SIMPLE.get(o.code, o.reason), steps, url, "Sede electrónica de la AEAT", "Ir a Hacienda", app,
                   "Certificado digital, Cl@ve o DNI electrónico.")


def for_profile(profile) -> dict:
    """{'antes': [...], 'tuyos': [...], 'resumen': str} con los trámites de este perfil."""
    if profile is None:
        return {"antes": BEFORE["persona"], "tuyos": [], "resumen": "Rellena tu perfil para ver tus trámites."}
    s = obligations(profile)
    cards = []
    for o in s.applicable:
        if o.code in SPECIAL:
            t = SPECIAL[o.code]
        elif o.code in MODELS:
            t = _model_card(o)
        else:
            continue
        cards.append({"t": t, "period": o.period, "reason": o.reason, "org": o.org})
    before = BEFORE["empresa"] if profile.is_entidad else BEFORE["persona"]
    return {"antes": before, "tuyos": cards, "resumen": s.headline}


def as_dict(profile, url_builder=None) -> dict:
    data = for_profile(profile)

    def one(t: Tramite, period="", reason="") -> dict:
        d = {"codigo": t.code, "titulo": t.title, "que_es": t.what, "pasos": t.steps, "enlace_oficial": t.url,
             "donde": t.where, "que_necesitas": t.needs}
        if period:
            d["cuando"] = period
        if reason:
            d["por_que_te_toca"] = reason
        if t.app and url_builder:
            endpoint, kw, label = t.app
            d["en_la_app"] = {"texto": label, "enlace": url_builder(endpoint, **kw)}
        return d

    return {"resumen": data["resumen"], "antes_de_empezar": [one(t) for t in data["antes"]],
            "tus_tramites": [one(c["t"], c["period"], c["reason"]) for c in data["tuyos"]]}


def links() -> dict[str, tuple[str, str]]:
    """{código de obligación: (enlace oficial, dónde)} para poner un botón junto a cada obligación."""
    out = {code: (m.url, {"AEAT": "Sede de la AEAT", "ATC": "Sede de la Agencia Tributaria Canaria",
                         "CIUDAD": "Web de tu Ciudad Autónoma"}[m.org]) for code, m in MODELS.items()}
    out["100"] = (RENTA, "Renta WEB")
    out.update({code: (t.url, t.where) for code, t in SPECIAL.items()})
    return out
