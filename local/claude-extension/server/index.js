#!/usr/bin/env node
/*
 * Gestión Autónomos · extensión de Claude Desktop (MCPB).
 *
 * Un solo servidor MCP (stdio) que acompaña al usuario de principio a fin:
 *   1. Antes de instalar: herramientas para comprobar el equipo e instalar la aplicación desde la conversación
 *      (lanza local/instalar.sh o local/instalar.ps1 en segundo plano y cuenta cómo va).
 *   2. Instalada: arranca el MCP local de la app (python local/mcp_local.py) y hace de puente con él. Claude ve
 *      todas sus herramientas (las de la app y las del ordenador) sin configurar nada más.
 *   3. Modo nube (opcional): si el usuario rellena «URL del MCP en la nube», hace de puente con ese servidor HTTP.
 *
 * Sin dependencias: solo Node (Claude Desktop ya lo trae).
 */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn, spawnSync } = require('child_process');

const VERSION = (() => {
  try { return JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'manifest.json'), 'utf8')).version; }
  catch (e) { return '1.0.0'; }
})();
const WIN = process.platform === 'win32';
const HOME = os.homedir();
const PROTOCOLS = ['2025-06-18', '2025-03-26', '2024-11-05'];

function conf(name, def) {
  const v = (process.env[name] || '').trim();
  return (!v || v.includes('${')) ? def : v;   // sin valor, Claude Desktop puede dejar el marcador tal cual
}
function expandHome(p) { return p.replace(/^~(?=$|[\\/])/, HOME); }

const GA_DIR = path.resolve(expandHome(conf('GA_DIR', path.join(HOME, 'gestion-autonomos'))));
const GA_HOME = path.resolve(expandHome(conf('GA_HOME', path.join(HOME, '.gestion-autonomos'))));
const CLOUD_URL = conf('GA_MCP_URL', '');
const CLOUD_TOKEN = conf('GA_MCP_TOKEN', '');
const GITHUB_TOKEN = conf('GA_GITHUB_TOKEN', '');
const VENV_PY = WIN ? path.join(GA_DIR, '.venv', 'Scripts', 'python.exe') : path.join(GA_DIR, '.venv', 'bin', 'python');
const MCP_LOCAL = path.join(GA_DIR, 'local', 'mcp_local.py');
const PROGRESS = path.join(GA_HOME, 'instalacion.json');
const INSTALLER_PID = path.join(GA_HOME, 'instalador.pid');
const INSTALL_LOG = path.join(GA_HOME, 'logs', 'instalacion.log');

function installed() {
  return fs.existsSync(VENV_PY) && fs.existsSync(MCP_LOCAL) && fs.existsSync(path.join(GA_DIR, '.env'));
}
function send(msg) { process.stdout.write(JSON.stringify(msg) + '\n'); }
function log(...a) { process.stderr.write('[gestion-autonomos] ' + a.join(' ') + '\n'); }
function ok(id, result) { send({ jsonrpc: '2.0', id, result }); }
function fail(id, code, message) { send({ jsonrpc: '2.0', id, error: { code, message } }); }
function textResult(data, isError) {
  const text = typeof data === 'string' ? data : JSON.stringify(data, null, 1);
  const r = { content: [{ type: 'text', text }], isError: !!isError };
  if (data && typeof data === 'object' && !isError) r.structuredContent = data;
  return r;
}
function readJson(p) {
  try { return JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '')); } catch (e) { return null; }
}
function tail(p, n) {
  try { return fs.readFileSync(p, 'utf8').split(/\r?\n/).filter(Boolean).slice(-n); } catch (e) { return []; }
}

// =================================================================================================================
// Servidor local de la app (python local/mcp_local.py), por stdio
// =================================================================================================================
let child = null;
let childReady = null;
let childBuf = '';
let childSeq = 1;
const childPending = new Map();

function startChild() {
  if (childReady) return childReady;
  child = spawn(VENV_PY, [MCP_LOCAL], {
    cwd: GA_DIR, env: Object.assign({}, process.env, { GA_HOME, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' }),
    stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true,
  });
  child.stdout.setEncoding('utf8');
  child.stdout.on('data', (chunk) => {
    childBuf += chunk;
    let i;
    while ((i = childBuf.indexOf('\n')) >= 0) {
      const line = childBuf.slice(0, i).trim();
      childBuf = childBuf.slice(i + 1);
      if (line) onChildLine(line);
    }
  });
  child.stderr.on('data', (d) => process.stderr.write(d));
  const me = child;
  child.on('exit', (code) => {
    log('El servidor local se ha cerrado (código ' + code + ').');
    if (child === me) { child = null; childReady = null; childBuf = ''; }
    for (const p of childPending.values()) p.reject(new Error('El servidor local de Gestión Autónomos se ha cerrado.'));
    childPending.clear();
  });
  child.on('error', (e) => log('No se pudo arrancar el servidor local: ' + e.message));
  childReady = childRequest('initialize', {
    protocolVersion: PROTOCOLS[0], capabilities: {}, clientInfo: { name: 'extension-gestion-autonomos', version: VERSION },
  }).then((r) => { childWrite({ jsonrpc: '2.0', method: 'notifications/initialized' }); return r; });
  childReady.catch(() => { childReady = null; });
  return childReady;
}
function childWrite(msg) { if (child) child.stdin.write(JSON.stringify(msg) + '\n'); }
function childRequest(method, params) {
  return new Promise((resolve, reject) => {
    if (!child) return reject(new Error('El servidor local no está en marcha.'));
    const id = 'ext-' + childSeq++;
    childPending.set(id, { resolve, reject });
    childWrite({ jsonrpc: '2.0', id, method, params: params || {} });
  });
}
function onChildLine(line) {
  let msg;
  try { msg = JSON.parse(line); } catch (e) { log('Salida no válida del servidor local: ' + line.slice(0, 200)); return; }
  if (msg.id !== undefined && childPending.has(msg.id)) {
    const p = childPending.get(msg.id);
    childPending.delete(msg.id);
    if (msg.error) p.reject(Object.assign(new Error(msg.error.message), { rpc: msg.error }));
    else p.resolve(msg.result);
  } else if (msg.method && msg.method.startsWith('notifications/')) {
    send(msg);   // p. ej. tools/list_changed tras una actualización
  }
}

// =================================================================================================================
// Modo nube: puente con el MCP HTTP de una instalación en un servidor
// =================================================================================================================
async function cloudRequest(method, params) {
  const r = await fetch(CLOUD_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream',
               Authorization: 'Bearer ' + CLOUD_TOKEN, 'MCP-Protocol-Version': PROTOCOLS[0] },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params: params || {} }),
  });
  if (r.status === 202) return {};
  const body = await r.json().catch(() => null);
  if (!body) throw new Error('El servidor en la nube respondió ' + r.status + '.');
  if (body.error) throw Object.assign(new Error(body.error.message), { rpc: body.error });
  return body.result;
}

// =================================================================================================================
// Instalación
// =================================================================================================================
let installer = null;
let installerExit = null;

// Una instalación lanzada antes de reiniciarse Claude Desktop (o la extensión, al cambiar un ajuste) puede seguir en
// marcha por su cuenta. Se reconoce porque el progreso sigue «en_curso» y es reciente, y porque el proceso de su PID
// existe y es el instalador (un PID antiguo puede ser hoy de otro programa, p. ej. tras reiniciar el ordenador).
const MAX_SIN_PROGRESO_MS = 45 * 60 * 1000;
function installerProcessAlive(pid) {
  try { process.kill(pid, 0); } catch (e) { return false; }   // EPERM: es de otro usuario, no es nuestro instalador
  try {
    if (WIN) {
      const r = spawnSync('tasklist', ['/FI', 'PID eq ' + pid, '/FO', 'CSV', '/NH'],
        { encoding: 'utf8', timeout: 10000, windowsHide: true });
      return /powershell/i.test(r.stdout || '');
    }
    const r = spawnSync('ps', ['-o', 'command=', '-p', String(pid)], { encoding: 'utf8', timeout: 10000 });
    return /instalar\.sh/.test(r.stdout || '');
  } catch (e) { return false; }
}
function otherInstallRunning() {
  const prog = readJson(PROGRESS);
  if (!prog || prog.estado !== 'en_curso') return false;
  const cuando = Date.parse(prog.actualizado || '');
  if (!cuando || Date.now() - cuando > MAX_SIN_PROGRESO_MS) return false;
  let pid = 0;
  try { pid = parseInt(fs.readFileSync(INSTALLER_PID, 'utf8'), 10); } catch (e) { return false; }
  return !!pid && installerProcessAlive(pid);
}
function installRunning() { return !!installer || otherInstallRunning(); }

function which(cmd, args) {
  try {
    const r = spawnSync(cmd, args || ['--version'], { encoding: 'utf8', timeout: 15000, windowsHide: true });
    return r.status === 0 ? (r.stdout || r.stderr || '').trim().split(/\r?\n/)[0] : '';
  } catch (e) { return ''; }
}
function findPython() {
  const cands = WIN ? [['py', ['-3', '--version']], ['python', ['--version']]]
    : [['python3.13', ['--version']], ['python3.12', ['--version']], ['python3.11', ['--version']],
       ['python3.10', ['--version']], ['/opt/homebrew/bin/python3', ['--version']], ['/usr/local/bin/python3', ['--version']],
       ['python3', ['--version']]];
  for (const [c, a] of cands) {
    const v = which(c, a);
    const m = /Python (\d+)\.(\d+)/.exec(v);
    if (m && (+m[1] > 3 || (+m[1] === 3 && +m[2] >= 10))) return v + ' (' + c + ')';
  }
  return '';
}

function checkComputer() {
  const prog = readJson(PROGRESS);
  const inst = installed();
  const gitV = which('git');
  const pyV = findPython();
  const out = {
    instalada: inst, instalacion_en_curso: installRunning(), modo: CLOUD_URL ? 'nube' : 'local',
    sistema: os.type() + ' ' + os.release() + ' (' + process.platform + ')', carpeta_aplicacion: GA_DIR,
    carpeta_configuracion: GA_HOME, git: gitV || 'no encontrado', python: pyV || 'no encontrado (3.10 o posterior)',
    token_github: GITHUB_TOKEN ? 'configurado' : 'no configurado', ultima_instalacion: prog,
  };
  const falta = [];
  if (!gitV) falta.push(WIN ? 'git (lo instalo con winget; Windows te pedirá permiso)'
    : process.platform === 'darwin' ? 'git (macOS abrirá una ventana para instalar las herramientas de Apple: acepta)'
      : 'git (instálalo con el gestor de paquetes: sudo apt install git)');
  if (!pyV) falta.push(WIN ? 'Python 3.10+ (lo instalo con winget o uv, sin permisos de administrador)'
    : 'Python 3.10+ (instalo uno propio con uv, sin permisos de administrador)');
  out.lo_que_falta_y_se_instala = falta;
  if (CLOUD_URL) out.siguiente = 'Modo nube: las herramientas son las de tu servidor. No hace falta instalar nada.';
  else if (inst) out.siguiente = 'Ya está instalada: usa estado_instalacion y avisos_pendientes.';
  else if (!GITHUB_TOKEN) out.siguiente = 'El repositorio es privado: antes de instalar, pide al usuario que añada un '
    + 'token de GitHub de solo lectura en Configuración → Extensiones → Gestión Autónomos → «Token de GitHub» (fine-grained, '
    + 'solo el repositorio gestion-autonomos, Contents: Read-only). Luego llama a instalar_gestion_autonomos.';
  else out.siguiente = 'Explica al usuario lo que se va a instalar y, con su «sí», llama a instalar_gestion_autonomos.';
  return out;
}

function startInstall(args) {
  if (installRunning()) return { en_curso: true, mensaje: 'La instalación ya está en marcha.', progreso: readJson(PROGRESS) };
  fs.mkdirSync(path.join(GA_HOME, 'logs'), { recursive: true });
  // El de la app ya instalada (el más reciente), el que va dentro del .mcpb o, en el repositorio, local/instalar.*
  const nombre = WIN ? 'instalar.ps1' : 'instalar.sh';
  const script = [path.join(GA_DIR, 'local', nombre), path.join(__dirname, '..', 'scripts', nombre),
                  path.join(__dirname, '..', '..', nombre)].find((p) => fs.existsSync(p));
  if (!script) return { en_curso: false, error: 'No encuentro el instalador (' + nombre + ') en la extensión: reinstálala.' };
  const env = Object.assign({}, process.env, {
    GA_DIR, GA_HOME, GA_DESDE_EXTENSION: '1', GA_NO_INTERACTIVO: '1',
  });
  for (const k of ['GA_MCP_URL', 'GA_MCP_TOKEN']) delete env[k];
  if (GITHUB_TOKEN) env.GA_GITHUB_TOKEN = GITHUB_TOKEN; else delete env.GA_GITHUB_TOKEN;
  const puerto = args.puerto || conf('GA_PUERTO', '');
  const dias = args.dias_aviso !== undefined ? args.dias_aviso : conf('GA_DIAS_AVISO', '');
  if (puerto) env.GA_PUERTO = String(Math.round(+puerto)); else delete env.GA_PUERTO;
  if (dias !== '') env.GA_DIAS_AVISO = String(Math.round(+dias)); else delete env.GA_DIAS_AVISO;
  if (args.abrir_navegador === false) env.GA_NO_ABRIR = '1';
  // Nombre y e-mail para dejar el alta de la cuenta rellena (la contraseña la escribe el usuario en la web)
  if (args.nombre) env.GA_NOMBRE = String(args.nombre).slice(0, 120); else delete env.GA_NOMBRE;
  if (args.email) env.GA_EMAIL = String(args.email).slice(0, 254); else delete env.GA_EMAIL;
  fs.writeFileSync(PROGRESS, JSON.stringify({ fase: 'Empezando', estado: 'en_curso', paso: 0, total: 8, mensaje: '',
    actualizado: new Date().toISOString() }));
  const cmd = WIN ? 'powershell.exe' : '/bin/bash';
  const argv = WIN ? ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script] : [script];
  installerExit = null;
  // Independiente de la extensión (otro grupo de procesos): si Claude Desktop se cierra o reinicia la extensión, la
  // instalación normalmente sigue y se consulta después con progreso_instalacion. Si el sistema la corta igualmente
  // (p. ej. un «job» de Windows que cierra todo lo de Claude Desktop), progreso_instalacion lo detecta y se repite.
  installer = spawn(cmd, argv, { cwd: HOME, env, stdio: 'ignore', windowsHide: true, detached: true });
  try { fs.writeFileSync(INSTALLER_PID, String(installer.pid || '')); } catch (e) { /* sin PID no se detecta */ }
  installer.on('error', (e) => {
    installer = null;
    installerExit = { code: -1, error: e.message };
  });
  installer.on('exit', (code) => {
    installer = null;
    try { fs.unlinkSync(INSTALLER_PID); } catch (e) { /* nada */ }
    installerExit = { code };
    if (code === 0 && installed() && !CLOUD_URL) {
      startChild().then(() => {
        send({ jsonrpc: '2.0', method: 'notifications/tools/list_changed' });
        send({ jsonrpc: '2.0', method: 'notifications/prompts/list_changed' });
      }).catch((e) => log('Instalada, pero el servidor local no arranca: ' + e.message));
    }
  });
  return {
    en_curso: true, script,
    que_va_a_pasar: [
      'Comprobar git y Python y, si faltan, instalarlos (el sistema puede pedir permiso: hay que aceptar).',
      'Descargar la aplicación de GitHub en ' + GA_DIR + '.',
      'Instalar sus dependencias (2-4 minutos la primera vez).',
      'Configurar la web local, la base de datos, el arranque automático (actualizaciones y avisos al encender) y '
        + 'abrir el navegador para crear la cuenta.',
    ],
    siguiente: 'Llama a progreso_instalacion cada 20-30 segundos y cuéntale al usuario cómo va. Tarda 3-6 minutos.',
  };
}

function installProgress() {
  const p = readJson(PROGRESS) || {};
  const running = installRunning();
  const out = Object.assign({ en_curso: running, instalada: installed() }, p);
  out.ultimas_lineas = tail(INSTALL_LOG, 15);
  if (running) {
    out.siguiente = 'Sigue en marcha: vuelve a mirar en 20-30 segundos.'
      + (p.mensaje ? ' Díselo al usuario: ' + p.mensaje : '');
  } else if (installerExit && installerExit.code !== 0) {
    out.estado = 'error';
    out.codigo_salida = installerExit.code;
    if (installerExit.error || !p.mensaje) out.mensaje = installerExit.error || ('El instalador terminó con el código '
      + installerExit.code + '. Mira «ultimas_lineas».');
    out.siguiente = 'Ha fallado: explica el error al usuario con «mensaje» y «ultimas_lineas»; cuando lo haya resuelto, '
      + 'vuelve a llamar a instalar_gestion_autonomos (es seguro repetirla).';
  } else if (p.estado === 'en_curso') {
    out.estado = 'error';
    out.mensaje = 'La instalación se interrumpió (¿se apagó el ordenador?). Vuelve a lanzarla: es seguro repetirla.';
    out.siguiente = 'Llama otra vez a instalar_gestion_autonomos.';
  } else if (installed()) {
    out.estado = 'ok';
    out.siguiente = 'Instalada. Si las herramientas de la app (estado_instalacion, abrir_aplicacion…) no aparecen, pide '
      + 'al usuario que cierre y abra Claude Desktop. Después: crear la cuenta (abrir_aplicacion con '
      + 'pantalla=crear_cuenta) y hacer la entrevista del perfil fiscal.';
  }
  return out;
}

const BOOT_TOOLS = [
  { name: 'comprobar_equipo', title: 'Comprobar el equipo para Gestión Autónomos',
    description: 'Dice si Gestión Autónomos está instalada en este ordenador, qué falta (git, Python, token de GitHub) '
      + 'y cuál es el siguiente paso. Llámala antes de instalar.',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
    annotations: { readOnlyHint: true } },
  { name: 'instalar_gestion_autonomos', title: 'Instalar Gestión Autónomos en este ordenador',
    description: 'Instala la aplicación en este ordenador (o la repara y actualiza si ya estaba): git y Python si '
      + 'faltan, descarga desde GitHub, dependencias, web local en http://127.0.0.1, arranque automático con '
      + 'actualizaciones y avisos, y abre el navegador para crear la cuenta. Corre en segundo plano (3-6 minutos): '
      + 'sigue su avance con progreso_instalacion. Pide el «sí» del usuario antes.',
    inputSchema: { type: 'object', properties: {
      puerto: { type: 'integer', minimum: 1024, maximum: 65535, description: 'Puerto de la web local (8710)' },
      dias_aviso: { type: 'integer', minimum: 0, maximum: 30, description: 'Días de antelación de los avisos (2)' },
      abrir_navegador: { type: 'boolean', description: 'Abrir la web al terminar (sí por defecto)' },
      nombre: { type: 'string', description: 'Nombre del usuario: el alta de la cuenta se abre ya rellena' },
      email: { type: 'string', description: 'E-mail del usuario (será su usuario en la web local)' },
    }, additionalProperties: false },
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true } },
  { name: 'progreso_instalacion', title: 'Cómo va la instalación',
    description: 'Fase, paso, mensaje para el usuario y últimas líneas del registro de la instalación en curso.',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
    annotations: { readOnlyHint: true } },
];

const INSTALL_PROMPT = {
  name: 'instalar', title: 'Instalar Gestión Autónomos en este ordenador',
  description: 'Comprueba el equipo, instala la app y te guía hasta tener la cuenta y el perfil fiscal listos.',
  arguments: [],
};
const INSTALL_PROMPT_TEXT = 'Quiero instalar Gestión Autónomos en este ordenador. Usa comprobar_equipo, explícame en '
  + 'pocas palabras qué vas a instalar, pregúntame mi nombre y mi e-mail para dejarme el alta preparada y, cuando te '
  + 'diga que sí, llama a instalar_gestion_autonomos. Ve contándome cómo va con progreso_instalacion. Al terminar, ayúdame a crear la cuenta en la web local, hazme la entrevista de mi '
  + 'perfil fiscal (pregúntame también qué modelos creo que tengo que presentar) y dime qué tengo que hacer.';

const BOOT_INSTRUCTIONS = 'Gestión Autónomos (gestión fiscal de autónomos y microempresas en España) todavía NO está '
  + 'instalada en este ordenador. Si el usuario quiere usarla o instalarla: comprobar_equipo → explícale qué se va a '
  + 'instalar (git y Python si faltan, la app desde GitHub, una web local en http://127.0.0.1 y el arranque automático '
  + 'con actualizaciones y avisos) y pregúntale su nombre y su e-mail (para dejarle el alta de la cuenta rellena; la '
  + 'contraseña se escribe en la web, nunca en el chat) → con su «sí», instalar_gestion_autonomos con nombre y '
  + 'email → progreso_instalacion cada 20-30 s contándole cómo va. Si el sistema pide permiso (Windows: '
  + '«¿Permitir cambios?», macOS: herramientas de Apple), dile que acepte. Al terminar se abre el navegador para crear su cuenta; después hazle la entrevista fiscal '
  + '(guardar_perfil_fiscal) y dile qué le toca.';

// =================================================================================================================
// Protocolo
// =================================================================================================================
function backend() {
  if (CLOUD_URL) return 'nube';
  if (installed()) return 'local';
  return null;
}
async function backendRequest(method, params) {
  if (backend() === 'nube') return cloudRequest(method, params);
  await startChild();
  return childRequest(method, params);
}

async function handle(msg) {
  const { id, method } = msg;
  const params = msg.params || {};
  const isRequest = id !== undefined && id !== null;
  try {
    if (method === 'initialize') {
      const v = PROTOCOLS.includes(params.protocolVersion) ? params.protocolVersion : PROTOCOLS[0];
      let instructions = BOOT_INSTRUCTIONS;
      if (backend()) {
        try {
          const r = backend() === 'nube' ? await cloudRequest('initialize', params) : await startChild();
          instructions = (r && r.instructions) || '';
          instructions += '\n\nExtensión: comprobar_equipo, instalar_gestion_autonomos (repara y actualiza) y '
            + 'progreso_instalacion siguen disponibles.';
        } catch (e) {
          instructions = 'Gestión Autónomos está instalada pero su servidor no arranca (' + e.message + '). Usa '
            + 'comprobar_equipo e instalar_gestion_autonomos para repararla.';
        }
      }
      return ok(id, { protocolVersion: v,
        capabilities: { tools: { listChanged: true }, prompts: { listChanged: true } },
        serverInfo: { name: 'gestion-autonomos', title: 'Gestión Autónomos', version: VERSION }, instructions });
    }
    if (method && method.startsWith('notifications/')) return;   // initialized, cancelled…
    if (method === 'ping') return ok(id, {});
    if (method === 'tools/list') {
      let tools = BOOT_TOOLS.slice();
      if (backend()) {
        try { tools = tools.concat(((await backendRequest('tools/list', {})) || {}).tools || []); }
        catch (e) { log('tools/list: ' + e.message); }
      }
      return ok(id, { tools });
    }
    if (method === 'tools/call') {
      const name = params.name;
      const args = params.arguments || {};
      if (name === 'comprobar_equipo') return ok(id, textResult(checkComputer()));
      if (name === 'instalar_gestion_autonomos') {
        if (CLOUD_URL) return ok(id, textResult('Estás en modo nube (URL del MCP en la nube rellena): no hace falta instalar nada.', true));
        if (child) { try { child.kill(); } catch (e) { /* se reinicia al terminar */ } }
        return ok(id, textResult(startInstall(args)));
      }
      if (name === 'progreso_instalacion') return ok(id, textResult(installProgress()));
      if (!backend()) {
        return ok(id, textResult('Gestión Autónomos aún no está instalada en este ordenador. Llama a comprobar_equipo y, '
          + 'con el «sí» del usuario, a instalar_gestion_autonomos.', true));
      }
      return ok(id, await backendRequest('tools/call', params));
    }
    if (method === 'prompts/list') {
      let prompts = [INSTALL_PROMPT];
      if (backend()) {
        try { prompts = prompts.concat(((await backendRequest('prompts/list', {})) || {}).prompts || []); }
        catch (e) { log('prompts/list: ' + e.message); }
      }
      return ok(id, { prompts });
    }
    if (method === 'prompts/get') {
      if (params.name === 'instalar') {
        return ok(id, { description: INSTALL_PROMPT.description,
          messages: [{ role: 'user', content: { type: 'text', text: INSTALL_PROMPT_TEXT } }] });
      }
      if (!backend()) return fail(id, -32602, 'Prompt no disponible hasta instalar Gestión Autónomos.');
      return ok(id, await backendRequest('prompts/get', params));
    }
    if (method === 'resources/list') return ok(id, { resources: [] });
    if (method === 'resources/templates/list') return ok(id, { resourceTemplates: [] });
    if (isRequest) return fail(id, -32601, 'Método no soportado: ' + method);
  } catch (e) {
    if (!isRequest) return;
    if (e.rpc) return fail(id, e.rpc.code || -32603, e.rpc.message || e.message);
    if (method === 'tools/call') return ok(id, textResult(e.message, true));
    return fail(id, -32603, e.message);
  }
}

// Mensajes de Claude Desktop: JSON-RPC, uno por línea. Se atienden en paralelo (una herramienta lenta no bloquea).
let inBuf = '';
let pendingWork = 0;
let inputClosed = false;
function maybeExit() {
  // Si Claude Desktop se cierra durante la instalación, esta sigue normalmente sola (proceso «detached»).
  if (inputClosed && pendingWork === 0) {
    if (child) { try { child.stdin.end(); } catch (e) { /* nada */ } }
    setTimeout(() => process.exit(0), 50);
  }
}
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => {
  inBuf += chunk;
  let i;
  while ((i = inBuf.indexOf('\n')) >= 0) {
    const line = inBuf.slice(0, i).trim();
    inBuf = inBuf.slice(i + 1);
    if (!line) continue;
    let msg;
    try { msg = JSON.parse(line); } catch (e) { fail(null, -32700, 'Parse error'); continue; }
    const batch = Array.isArray(msg) ? msg : [msg];
    for (const m of batch) {
      pendingWork++;
      handle(m).catch((e) => log(e.stack || e.message)).finally(() => { pendingWork--; maybeExit(); });
    }
  }
});
process.stdin.on('end', () => { inputClosed = true; maybeExit(); });
process.on('SIGTERM', () => { if (child) child.kill(); process.exit(0); });
