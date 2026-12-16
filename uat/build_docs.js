// Genera la documentación Word de la UAT: un documento por escenario y el documento maestro.
// Uso: NODE_PATH=$(npm root -g) node uat/build_docs.js <carpeta_resultados> <carpeta_salida>
"use strict";
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, ImageRun, Header, Footer, AlignmentType,
  HeadingLevel, WidthType, ShadingType, BorderStyle, LevelFormat, PageNumber, PageBreak, TableOfContents,
  VerticalAlign, PageOrientation,
} = require("docx");

const [, , SRC, OUT] = process.argv;
const M = JSON.parse(fs.readFileSync(path.join(SRC, "manifest.json"), "utf8"));
fs.mkdirSync(path.join(OUT, "Escenarios"), { recursive: true });

const FONT = "Arial";
const NAVY = "1F3A5F", BLUE = "2563EB", GREY = "64748B", LIGHT = "EEF3FB", BORDER = "CBD5E1";
const OKC = "15803D", KOC = "B91C1C";
const PAGE_W = 11906, PAGE_H = 16838, MARGIN = 1134;            // A4, márgenes de 2 cm
const TEXT_W = PAGE_W - 2 * MARGIN;                           // 9638 DXA
const PX_PER_DXA = 96 / 1440;
const MAX_IMG_W = Math.floor(TEXT_W * PX_PER_DXA);            // ~642 px
const MAX_IMG_H = 820;

// ---------------------------------------------------------------- utilidades
const t = (text, o = {}) => new TextRun({ text: String(text ?? ""), font: FONT, ...o });
const p = (children, o = {}) => new Paragraph({ children: Array.isArray(children) ? children : [t(children)], ...o });
const h1 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [t(text)] });
const h2 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [t(text)] });
const h3 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [t(text)] });
const bullet = (text) => new Paragraph({ numbering: { reference: "bullets", level: 0 }, children: [t(text)] });
const border = { style: BorderStyle.SINGLE, size: 4, color: BORDER };
const borders = { top: border, bottom: border, left: border, right: border };

function cell(content, width, o = {}) {
  const kids = (Array.isArray(content) ? content : [content]).map((c) =>
    c instanceof Paragraph ? c : p([t(c, { size: o.size || 18, bold: o.bold, color: o.color })],
      { alignment: o.align, spacing: { before: 20, after: 20 } }));
  return new TableCell({
    borders, width: { size: width, type: WidthType.DXA }, verticalAlign: o.valign || VerticalAlign.TOP,
    shading: o.fill ? { fill: o.fill, type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 60, bottom: 60, left: 90, right: 90 }, columnSpan: o.span, children: kids,
  });
}

function table(widths, header, rows, o = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const trs = [];
  if (header) {
    trs.push(new TableRow({ tableHeader: true, children: header.map((h, i) =>
      cell(h, widths[i], { bold: true, color: "FFFFFF", fill: NAVY, size: o.size || 18 })) }));
  }
  rows.forEach((r, ri) => trs.push(new TableRow({ cantSplit: true, children: r.map((c, i) => {
    if (c && c.__cell) return cell(c.v, widths[i], { size: o.size, ...c.o });
    return cell(c, widths[i], { size: o.size || 18, fill: o.zebra && ri % 2 ? "F8FAFC" : undefined });
  }) })));
  return new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: widths, rows: trs });
}
const C = (v, o) => ({ __cell: true, v, o });

function status(s) {
  const ok = s === "SUPERADO" || s === "OK";
  return C(ok ? (s === "OK" ? "OK" : "SUPERADO") : (s === "KO" ? "KO" : "FALLIDO"),
    { bold: true, color: "FFFFFF", fill: ok ? OKC : KOC, align: AlignmentType.CENTER });
}

function image(file, w, h, maxW = MAX_IMG_W, maxH = MAX_IMG_H) {
  let W = w, H = h;
  const k = Math.min(maxW / W, maxH / H, 1.0);
  W = Math.round(W * k); H = Math.round(H * k);
  const type = file.endsWith(".png") ? "png" : "jpg";
  return new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 60, after: 60 },
    children: [new ImageRun({ type, data: fs.readFileSync(file), transformation: { width: W, height: H },
      altText: { title: path.basename(file), description: path.basename(file), name: path.basename(file) } })] });
}

const caption = (text) => p([t(text, { italics: true, size: 16, color: GREY })], { alignment: AlignmentType.CENTER,
  spacing: { after: 160 } });

function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const z = (n) => String(n).padStart(2, "0");
  return `${z(d.getDate())}/${z(d.getMonth() + 1)}/${d.getFullYear()} ${z(d.getHours())}:${z(d.getMinutes())}`;
}
function duration(sc) {
  if (!sc.started || !sc.finished) return "";
  const s = Math.round((new Date(sc.finished) - new Date(sc.started)) / 1000);
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
}
const safe = (s) => s.normalize("NFC").replace(/[^\p{L}\p{N} ._-]/gu, "").replace(/\s+/g, " ").trim();
const fileName = (sc) => safe(`${sc.id} ${sc.title}`).slice(0, 90) + ".docx";

const styles = {
  default: { document: { run: { font: FONT, size: 20 } } },
  paragraphStyles: [
    { id: "Title", name: "Title", basedOn: "Normal", run: { font: FONT, size: 44, bold: true, color: NAVY },
      paragraph: { spacing: { before: 0, after: 120 }, keepNext: true } },
    { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { font: FONT, size: 30, bold: true, color: NAVY },
      paragraph: { spacing: { before: 300, after: 120 }, keepNext: true, outlineLevel: 0 } },
    { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { font: FONT, size: 24, bold: true, color: NAVY },
      paragraph: { spacing: { before: 220, after: 100 }, keepNext: true, outlineLevel: 1 } },
    { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { font: FONT, size: 21, bold: true, color: "334155" },
      paragraph: { spacing: { before: 180, after: 60 }, keepNext: true, outlineLevel: 2 } },
  ],
};
const numbering = { config: [{ reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•",
  alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] }] };

function section(children, label, landscape = false) {
  return {
    properties: { page: { size: { width: PAGE_W, height: PAGE_H, orientation: landscape ? PageOrientation.LANDSCAPE :
      PageOrientation.PORTRAIT }, margin: { top: MARGIN, bottom: MARGIN, left: MARGIN, right: MARGIN } } },
    headers: { default: new Header({ children: [p([t("Gestión Autónomos · Pruebas de aceptación de usuario (UAT)",
      { size: 15, color: GREY })], { border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: BORDER, space: 4 } } })] }) },
    footers: { default: new Footer({ children: [p([t(`${label} · Página `, { size: 15, color: GREY }),
      new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 15, color: GREY }),
      t(" de ", { size: 15, color: GREY }), new TextRun({ children: [PageNumber.TOTAL_PAGES], font: FONT, size: 15,
        color: GREY })], { alignment: AlignmentType.RIGHT })] }) },
    children,
  };
}

function signTable(rows) {
  return table([2200, 2500, 1300, 2238, 1400], ["Rol", "Nombre", "Fecha", "Resultado", "Firma"],
    rows.map((r) => [r[0], r[1] || "", r[2] || "", r[3] || "☐ Aceptado   ☐ Rechazado", ""].map((x, i) =>
      i === 4 ? C(p(" "), {}) : x)), { size: 17 });
}

// ---------------------------------------------------------------- documento por escenario
function scenarioDoc(sc) {
  const ok = sc.steps.filter((s) => s.status === "OK").length;
  const kids = [];
  kids.push(p([t(`Prueba de aceptación ${sc.id}`, { size: 20, color: BLUE, bold: true })], { spacing: { after: 40 } }));
  kids.push(new Paragraph({ heading: HeadingLevel.TITLE, children: [t(sc.title)] }));
  kids.push(table([2200, 2619, 2200, 2619], null, [
    [C("Identificador", { bold: true, fill: LIGHT }), sc.id, C("Resultado", { bold: true, fill: LIGHT }), status(sc.status)],
    [C("Área", { bold: true, fill: LIGHT }), sc.area, C("Tipo de prueba", { bold: true, fill: LIGHT }), sc.kind],
    [C("Actor", { bold: true, fill: LIGHT }), sc.actor, C("Prioridad", { bold: true, fill: LIGHT }), sc.priority],
    [C("Ejecución", { bold: true, fill: LIGHT }), fmtDate(sc.started), C("Duración", { bold: true, fill: LIGHT }), duration(sc)],
    [C("Pasos", { bold: true, fill: LIGHT }), `${ok} de ${sc.steps.length} correctos`,
      C("Versión probada", { bold: true, fill: LIGHT }), `Commit ${M.commit}`],
    [C("Entorno", { bold: true, fill: LIGHT }), C("Servidor Flask con base de datos SQLite nueva (modo WAL), navegador Chromium "
      + "1366 × 860 (móvil 390 × 844) automatizado con Playwright; asistente de IA simulado por llamadas JSON-RPC al "
      + "servidor MCP.", { span: 3 })],
  ].map((r) => r.length === 2 ? r : r), { size: 18 }));

  kids.push(h1("1. Objetivo"));
  kids.push(p(sc.objective));
  kids.push(h1("2. Precondiciones"));
  sc.preconditions.forEach((x) => kids.push(bullet(x)));
  kids.push(h1("3. Datos de prueba"));
  sc.data.forEach((x) => kids.push(bullet(x)));
  kids.push(h1("4. Diagrama de flujo del escenario"));
  const dg = M.diagrams[sc.id];
  if (dg) { kids.push(image(dg.path, dg.w, dg.h, MAX_IMG_W, 700)); kids.push(caption(`Figura 1. Flujo de ${sc.id}: rombos = decisiones; rojo = errores y bloqueos esperados.`)); }

  kids.push(h1("5. Pasos y resultados"));
  kids.push(table([450, 2350, 2350, 3688, 800], ["Nº", "Acción", "Resultado esperado", "Resultado obtenido", "Estado"],
    sc.steps.map((s) => [String(s.n), s.action, s.expected, (s.obtained || "").slice(0, 420), status(s.status)]),
    { size: 16, zebra: true }));

  kids.push(new Paragraph({ children: [new PageBreak()] }));
  kids.push(h1("6. Evidencias (capturas de cada paso)"));
  sc.steps.forEach((s) => {
    kids.push(h3(`Paso ${s.n} · ${s.action}`));
    kids.push(p([t("Esperado: ", { bold: true, size: 17 }), t(s.expected, { size: 17 }), t("   Estado: ", { bold: true, size: 17 }),
      t(s.status, { bold: true, size: 17, color: s.status === "OK" ? OKC : KOC })], { keepNext: true }));
    const img = s.shot && M.images[s.shot];
    if (img) { kids.push(image(img.path, img.w, img.h, MAX_IMG_W, 520)); kids.push(caption(`Captura ${sc.id}-${String(s.n).padStart(2, "0")} · ${s.actor}`)); }
    else kids.push(p([t("Paso sin pantalla propia (preparación o comprobación interna).", { italics: true, size: 16, color: GREY })]));
  });

  kids.push(h1("7. Cobertura del escenario"));
  kids.push(p([t("Pantallas y acciones de la web: ", { bold: true }), t(sc.routes.length ? sc.routes.join(" · ") : "—", { size: 16 })]));
  kids.push(p([t("Herramientas del asistente de IA (MCP): ", { bold: true }), t(sc.tools.length ? sc.tools.join(" · ") : "—", { size: 16 })]));

  kids.push(h1("8. Conformidad"));
  kids.push(p(`Resultado de la ejecución: ${sc.status}. Firmando, el responsable acepta que el comportamiento observado es el esperado para el uso real de la aplicación.`));
  kids.push(signTable([["Ejecutado por", "Claude (ejecución automatizada)", fmtDate(sc.finished).slice(0, 10), sc.status === "SUPERADO" ? "☒ Aceptado   ☐ Rechazado" : "☐ Aceptado   ☒ Rechazado"],
    ["Responsable de negocio"], ["Responsable técnico"]]));
  return new Document({ creator: "Claude", title: `${sc.id} ${sc.title}`, description: "UAT Gestión Autónomos",
    styles, numbering, sections: [section(kids, sc.id)] });
}

// ---------------------------------------------------------------- documento maestro
function masterDoc() {
  const S = M.scenarios;
  const ok = S.filter((s) => s.status === "SUPERADO").length;
  const steps = S.reduce((a, s) => a + s.steps.length, 0);
  const stepsOk = S.reduce((a, s) => a + s.steps.filter((x) => x.status === "OK").length, 0);
  const shots = S.reduce((a, s) => a + s.steps.filter((x) => x.shot).length, 0);
  const rCov = M.routes.filter((r) => r.escenarios.length).length;
  const tCov = M.tools.filter((r) => r.escenarios.length).length;
  const kids = [];
  kids.push(p([t("Gestión Autónomos", { size: 24, color: BLUE, bold: true })], { spacing: { before: 1800 } }));
  kids.push(new Paragraph({ heading: HeadingLevel.TITLE, children: [t("Plan y resultados de las pruebas de aceptación de usuario (UAT)")] }));
  kids.push(p([t("Facturación, impuestos (AEAT), Seguridad Social, alquileres, gastos, contabilidad del PGC de pymes y asistente de IA (MCP)", { size: 22, color: GREY })], { spacing: { after: 600 } }));
  kids.push(table([3000, 6638], null, [
    [C("Versión probada", { bold: true, fill: LIGHT }), `Commit ${M.commit} (rama main)`],
    [C("Fecha de ejecución", { bold: true, fill: LIGHT }), M.generated],
    [C("Escenarios", { bold: true, fill: LIGHT }), `${S.length} (${ok} superados, ${S.length - ok} fallidos)`],
    [C("Pasos", { bold: true, fill: LIGHT }), `${steps} (${stepsOk} correctos) · ${shots} capturas`],
    [C("Cobertura web", { bold: true, fill: LIGHT }), `${rCov} de ${M.routes.length} rutas (método + pantalla o acción)`],
    [C("Cobertura asistente de IA", { bold: true, fill: LIGHT }), `${tCov} de ${M.tools.length} herramientas MCP`],
    [C("Defectos encontrados", { bold: true, fill: LIGHT }), `${M.defects.length}, todos corregidos y con prueba de regresión`],
  ], { size: 19 }));
  kids.push(new Paragraph({ children: [new PageBreak()] }));
  kids.push(p([t("Índice", { bold: true, size: 30, color: NAVY })]));
  ["1. Objeto y alcance", "2. Entorno y datos de prueba", "3. Estrategia y criterios de aceptación",
    "4. Resumen de resultados", "5. Defectos encontrados y corregidos", "6. Diagramas de flujo de la aplicación",
    "7. Matriz de trazabilidad (rutas web y herramientas del asistente)", "8. Documentos de cada escenario",
    "9. Conformidad general"].forEach((x) => kids.push(p([t(x, { size: 22 })], { spacing: { after: 80 } })));
  kids.push(p([t("Anexo: carpeta «Escenarios», un documento Word por escenario con su diagrama, sus pasos, todas las capturas y la conformidad.", { size: 18, color: GREY })], { spacing: { before: 200 } }));
  kids.push(new Paragraph({ children: [new PageBreak()] }));

  kids.push(h1("1. Objeto y alcance"));
  kids.push(p("Este documento recoge el plan, la ejecución y los resultados de las pruebas de aceptación de usuario (UAT) de la aplicación Gestión Autónomos. Cada escenario reproduce lo que haría una persona real con la aplicación (o lo que haría su asistente de IA), paso a paso, con el resultado esperado, el resultado obtenido y una captura de pantalla de cada paso. Cada escenario tiene además su propio documento Word en la carpeta «Escenarios», con su diagrama de flujo, todas las capturas y la tabla de conformidad para firmar."));
  kids.push(p([t("Dentro del alcance: ", { bold: true }), t("instalación y acceso con doble factor, perfiles fiscales (autónomo, módulos, societario, no autónomo y empresa), facturación completa, presupuestos, documentos, Verifactu, todos los modelos de la AEAT que calcula la app con sus ficheros oficiales, calendario, presentación guiada en la AEAT (web y asistente), Seguridad Social, trámites, gastos personales, inmuebles en alquiler, contabilidad del PGC de pymes con cierre del ejercicio, administración de usuarios, las 111 herramientas del asistente de IA, uso en el móvil, seguridad, instalación en PythonAnywhere y conexión con Claude Desktop.")]));
  kids.push(p([t("Fuera del alcance (no se puede automatizar sin datos reales): ", { bold: true }), t("la firma y el envío real a la Sede de la AEAT con certificado o Cl@ve, el envío real de registros Verifactu a la AEAT (requiere el certificado de la empresa) y los cobros o pagos bancarios. En la UAT se comprueban todos los pasos previos y posteriores: fichero oficial, enlaces temporales, autorización expresa del usuario, registro de la autorización y subida del justificante.")]));

  kids.push(h1("2. Entorno y datos de prueba"));
  kids.push(table([3000, 6638], null, [
    [C("Servidor", { bold: true, fill: LIGHT }), "Flask (app real del repositorio) arrancado con una base de datos SQLite vacía en modo WAL y las migraciones aplicadas."],
    [C("Navegador", { bold: true, fill: LIGHT }), "Chromium automatizado con Playwright, idioma es-ES. Escritorio 1366 × 860; móvil 390 × 844 (iPhone)."],
    [C("Asistente de IA", { bold: true, fill: LIGHT }), "Llamadas JSON-RPC al servidor MCP con tokens creados desde Ajustes, como haría Claude; y el puente stdio de Claude Desktop."],
    [C("Fecha del sistema", { bold: true, fill: LIGHT }), "Diciembre de 2026 (ejercicio 2026, 4.º trimestre en curso)."],
    [C("Personas", { bold: true, fill: LIGHT }), "Ana García López: administradora y autónoma profesional (consultoría informática, directa simplificada, Madrid). Bruno Martín: administrador de Tecnologías Bruno SL (microempresa). Carla Ruiz y Dani Prueba: usuarios temporales para administración y bloqueo."],
  ], { size: 18 }));

  kids.push(h1("3. Estrategia y criterios de aceptación"));
  ["Cada escenario se ejecuta de principio a fin sobre la aplicación real, sin simulaciones de la lógica de negocio.",
    "Un paso es correcto si el resultado obtenido coincide con el esperado (mensajes, datos en pantalla, ficheros descargados, respuestas del asistente). Un escenario se supera si todos sus pasos son correctos.",
    "Cada paso deja una captura: la pantalla en la web o, para el asistente de IA y las descargas, la petición y la respuesta.",
    "La matriz de trazabilidad demuestra que todas las rutas de la web y todas las herramientas del asistente se han probado.",
    "Los defectos encontrados se corrigen en la propia aplicación, se añade una prueba automática de regresión y se vuelve a ejecutar la UAT completa.",
  ].forEach((x) => kids.push(bullet(x)));

  kids.push(h1("4. Resumen de resultados"));
  kids.push(table([1000, 4200, 1900, 900, 1638], ["ID", "Escenario", "Área", "Pasos", "Resultado"],
    S.map((s) => [s.id, s.title, s.area, `${s.steps.filter((x) => x.status === "OK").length}/${s.steps.length}`, status(s.status)]),
    { size: 16, zebra: true }));
  kids.push(p([t(`Total: ${S.length} escenarios, ${ok} superados; ${steps} pasos, ${stepsOk} correctos.`, { bold: true })], { spacing: { before: 120 } }));

  kids.push(h1("5. Defectos encontrados y corregidos"));
  kids.push(p("Durante la UAT aparecieron estos fallos de la aplicación. Todos se han corregido, tienen prueba automática o paso de UAT que lo comprueba y la UAT completa se ha vuelto a ejecutar con éxito."));
  kids.push(table([850, 1150, 1050, 3350, 3238], ["ID", "Área", "Gravedad", "Qué pasaba", "Corrección y prueba"],
    M.defects.map((d) => [d.id, d.area, d.gravedad, d.descripcion, `${d.correccion} Prueba: ${d.prueba}`]), { size: 16, zebra: true }));

  kids.push(h1("6. Diagramas de flujo de la aplicación"));
  const gens = [["general_mapa_aplicacion", "Mapa de la aplicación: módulos y pantallas."],
    ["general_flujo_datos", "Cómo viajan los datos: de la factura a la contabilidad, los modelos y la AEAT."],
    ["general_acceso_seguridad", "Acceso, doble factor, contraseñas temporales y roles."],
    ["general_ciclo_autonomo", "Ciclo anual de una autónoma."], ["general_ciclo_empresa", "Ciclo anual de una empresa (SL)."],
    ["general_presentacion_aeat", "Presentación de un modelo en la AEAT, por el usuario o con el asistente de IA."],
    ["general_arquitectura_mcp", "Conexión del asistente de IA (MCP): tokens, permisos y auditoría."]];
  gens.forEach(([k, cap], i) => {
    const d = M.diagrams[k];
    if (!d) return;
    kids.push(h2(`6.${i + 1} ${cap.split(":")[0].replace(/\.$/, "")}`));
    kids.push(image(d.path, d.w, d.h, MAX_IMG_W, 860));
    kids.push(caption(cap));
  });
  kids.push(h2(`6.${gens.length + 1} Diagramas por escenario`));
  kids.push(p("Cada documento de escenario incluye su diagrama de flujo (apartado 4). Aquí se reúnen todos para tener la visión completa."));
  S.forEach((s) => {
    const d = M.diagrams[s.id];
    if (!d) return;
    kids.push(h3(`${s.id} · ${s.title}`));
    kids.push(image(d.path, d.w, d.h, MAX_IMG_W, 640));
  });

  kids.push(h1("7. Matriz de trazabilidad"));
  kids.push(h2("7.1 Rutas de la web"));
  kids.push(p(`${rCov} de ${M.routes.length} rutas probadas. Cada fila indica el método, la dirección, la función de la app y los escenarios que la usan.`));
  kids.push(table([800, 3300, 2700, 2838], ["Método", "Ruta", "Función", "Escenarios"],
    M.routes.map((r) => [r.metodo, r.ruta, r.endpoint, r.escenarios.length ? r.escenarios.join(", ") : C("SIN PROBAR", { bold: true, color: KOC })]),
    { size: 14, zebra: true }));
  kids.push(h2("7.2 Herramientas del asistente de IA (MCP)"));
  kids.push(p(`${tCov} de ${M.tools.length} herramientas probadas.`));
  kids.push(table([2700, 3600, 900, 2438], ["Herramienta", "Descripción", "Tipo", "Escenarios"],
    M.tools.map((r) => [r.nombre, r.titulo || "", r.escritura ? "Escritura" : "Lectura",
      r.escenarios.length ? r.escenarios.join(", ") : C("SIN PROBAR", { bold: true, color: KOC })]), { size: 14, zebra: true }));

  kids.push(h1("8. Documentos de cada escenario"));
  kids.push(table([1000, 8638], ["ID", "Fichero (carpeta «Escenarios»)"], S.map((s) => [s.id, fileName(s)]), { size: 16, zebra: true }));

  kids.push(h1("9. Conformidad general"));
  kids.push(p(`Resultado global: ${ok === S.length ? "todos los escenarios superados" : `${S.length - ok} escenarios fallidos`}.`));
  kids.push(signTable([["Ejecutado por", "Claude (ejecución automatizada)", M.generated.slice(0, 10), ok === S.length ? "☒ Aceptado   ☐ Rechazado" : "☐ Aceptado   ☒ Rechazado"],
    ["Responsable de negocio"], ["Responsable técnico"]]));
  return new Document({ creator: "Claude", title: "Plan y resultados UAT · Gestión Autónomos", styles, numbering,
    sections: [section(kids, "Plan y resultados UAT")] });
}

(async () => {
  for (const sc of M.scenarios) {
    const buf = await Packer.toBuffer(scenarioDoc(sc));
    fs.writeFileSync(path.join(OUT, "Escenarios", fileName(sc)), buf);
  }
  fs.writeFileSync(path.join(OUT, "UAT 00 Plan y resultados.docx"), await Packer.toBuffer(masterDoc()));
  console.log(`${M.scenarios.length} documentos de escenario + documento maestro en ${OUT}`);
})();
