# =============================================================================
#  Gestión Autónomos · Instalación LOCAL (Windows 10 y 11)
# =============================================================================
#
#  Instala la aplicación en tu ordenador, para ti solo:
#    1. Comprueba git y Python 3.10+. Si faltan, los instala con winget (Windows pide permiso: pulsa «Sí»);
#       si no hay winget, instala un Python propio con «uv», sin permisos de administrador.
#    2. Descarga la aplicación desde GitHub (o la actualiza si ya estaba).
#    3. Crea el entorno de Python e instala las dependencias.
#    4. Configura la web local (http://127.0.0.1:8710), la base de datos, el arranque al iniciar sesión (busca
#       actualizaciones, arranca la web y lanza los avisos de plazos) y el MCP en Claude Desktop.
#    5. Abre el navegador para que crees tu cuenta. Después, en Claude Desktop: «Empieza con Gestión Autónomos».
#
#  CÓMO SE USA: copia y pega esta línea en PowerShell (sin permisos de administrador)
#    irm https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/instalar.ps1 -OutFile "$env:TEMP\instalar-ga.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\instalar-ga.ps1"
#  Desde una copia del repositorio: powershell -ExecutionPolicy Bypass -File local\instalar.ps1
#  o lo lanza la extensión de Claude Desktop (local\claude-extension), sin preguntas.
#
#  VARIABLES (opcionales): GA_DIR, GA_REPO_URL, GA_GITHUB_TOKEN (solo con un repositorio privado), GA_RAMA, GA_PUERTO, GA_DIAS_AVISO, GA_DESDE_EXTENSION,
#  GA_NO_INTERACTIVO, GA_NO_ABRIR, GA_NOMBRE, GA_EMAIL (las mismas que instalar.sh).
#  Se puede volver a ejecutar: actualiza y repara sin tocar tus datos (instance\ y .env).
#  Software libre «tal cual», sin garantías (LICENSE). Lee el descargo de responsabilidad del README.
#  Compatible con Windows PowerShell 5.1 (el que trae Windows). Guardado en UTF-8 con BOM.
# =============================================================================
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }   # sin consola (desde la extensión) no hay que
$env:PYTHONIOENCODING = 'utf-8'   # si no, los acentos de lo que escribe Python llegan mal al registro
# Windows PowerShell 5.1 puede usar TLS 1.0 por defecto: GitHub y astral.sh exigen TLS 1.2
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

function Valor($nombre, $defecto) {
  $v = [Environment]::GetEnvironmentVariable($nombre)
  if ([string]::IsNullOrWhiteSpace($v)) { return $defecto } else { return $v }
}

$RepoUrl = Valor 'GA_REPO_URL' 'https://github.com/myhousevpn/gestion-autonomos.git'
$Rama = Valor 'GA_RAMA' 'main'
$GaHome = Valor 'GA_HOME' (Join-Path $env:USERPROFILE '.gestion-autonomos')
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Padre = Split-Path -Parent $ScriptDir
$GaDir = Valor 'GA_DIR' ''
if (-not $GaDir) {
  if ((Test-Path (Join-Path $Padre '.git')) -and (Test-Path (Join-Path $Padre 'wsgi.py'))) { $GaDir = $Padre }
  else { $GaDir = Join-Path $env:USERPROFILE 'gestion-autonomos' }
}
$env:GA_HOME = $GaHome
$env:GA_DIR = $GaDir
New-Item -ItemType Directory -Force -Path (Join-Path $GaHome 'logs'), (Join-Path $GaHome 'bin') | Out-Null
$Log = Join-Path $GaHome 'logs\instalacion.log'
$Total = 8
$Interactivo = [Environment]::UserInteractive -and -not $env:GA_NO_INTERACTIVO -and -not $env:GA_DESDE_EXTENSION
$Utf8 = New-Object System.Text.UTF8Encoding $false

function Escribir($texto) {
  Write-Host $texto
  [IO.File]::AppendAllText($Log, $texto + "`r`n", $Utf8)
}
function Progreso($fase, $estado, $paso, $mensaje) {
  $o = [ordered]@{ fase = $fase; estado = $estado; paso = $paso; total = $Total; mensaje = $mensaje;
                   actualizado = (Get-Date -Format 's') }
  [IO.File]::WriteAllText((Join-Path $GaHome 'instalacion.json'), ($o | ConvertTo-Json -Compress), $Utf8)
}
function Paso($texto, $n, $mensaje) { Escribir ''; Escribir "==> [$n/$Total] $texto"; Progreso $texto 'en_curso' $n $mensaje }
function Ok($t) { Escribir "    OK  $t" }
function Info($t) { Escribir "    ·   $t" }
function Fallo($t) {
  Escribir ''; Escribir "    ERROR  $t"; Escribir "    (registro completo: $Log)"
  Progreso 'Error' 'error' 0 $t
  exit 1
}
function Refrescar-Path {
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
              [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Salida($exe, [string[]]$argumentos) {
  # Primera línea de lo que escribe un programa por stdout ('' si falla), sin que stderr pare el instalador.
  $ErrorActionPreference = 'Continue'
  try { $o = & $exe @argumentos 2>$null } catch { return '' }
  if ($LASTEXITCODE -ne 0 -or $null -eq $o) { return '' }
  return ([string]@($o)[0]).Trim()
}
function Ejecutar($exe, [string[]]$argumentos) {
  # Ejecuta un programa, guarda su salida en el registro y devuelve el código de salida. En Windows PowerShell 5.1
  # lo que un programa escribe en stderr (git, pip) se convierte en error y, con «Stop», pararía el instalador.
  $ErrorActionPreference = 'Continue'
  $salida = & $exe @argumentos 2>&1
  foreach ($l in $salida) { [IO.File]::AppendAllText($Log, "$l`r`n", $Utf8) }
  return $LASTEXITCODE
}

Escribir "=== Instalación $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') en $GaDir ==="
Escribir "Úsala bajo tu responsabilidad: se ofrece «tal cual», sin garantías, y no sustituye a un asesor fiscal."
Escribir 'Descargo completo: https://github.com/myhousevpn/gestion-autonomos#descargo-de-responsabilidad'
trap { Fallo ("Error inesperado: " + $_.Exception.Message) }

# =============================================================================
Paso 'Comprobando el equipo' 1 ''
# =============================================================================
Info ("Windows " + [Environment]::OSVersion.Version)
$TieneWinget = [bool](Get-Command winget -ErrorAction SilentlyContinue)

function Buscar-Git {
  $g = Get-Command git -ErrorAction SilentlyContinue
  if ($g) { return $g.Source }
  foreach ($p in @("$env:ProgramFiles\Git\cmd\git.exe", "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe")) {
    if (Test-Path $p) { return $p }
  }
  return $null
}
$Git = Buscar-Git
if (-not $Git) {
  if (-not $TieneWinget) { Fallo 'Falta git. Instálalo desde https://git-scm.com/download/win y vuelve a ejecutarme.' }
  Info 'Falta git: lo instalo con winget. Si Windows pregunta si permites cambios, pulsa «Sí».'
  Progreso 'Instalando git' 'en_curso' 1 'Instalando git con winget. Si Windows pide permiso, pulsa «Sí».'
  Ejecutar 'winget' @('install', '-e', '--id', 'Git.Git', '--silent', '--accept-package-agreements',
                      '--accept-source-agreements') | Out-Null
  Refrescar-Path
  $Git = Buscar-Git
  if (-not $Git) { Fallo 'No se pudo instalar git. Instálalo desde https://git-scm.com/download/win y repite.' }
}
Ok ("git: $Git")

function Python-Valido($exe, [string[]]$pre) {
  if (-not $exe) { return $false }
  if ($exe -like '*\WindowsApps\*') { return $false }   # acceso directo de la Microsoft Store, no es Python
  $ErrorActionPreference = 'Continue'
  try {
    $code = 'import sys, venv, ensurepip; sys.exit(0 if sys.version_info >= (3, 10) else 1)'
    & $exe @pre -c $code 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
  } catch { return $false }
}
function Buscar-Python {
  $py = Get-Command py -ErrorAction SilentlyContinue
  if ($py) {
    foreach ($v in @('-3.13', '-3.12', '-3.11', '-3.10')) {
      if (Python-Valido $py.Source @($v)) {
        $exe = Salida $py.Source @($v, '-c', 'import sys; print(sys.executable)')
        if ($exe) { return $exe }
      }
    }
  }
  foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
                   "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
                   "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
                   "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe")) {
    if ((Test-Path $c) -and (Python-Valido $c @())) { return $c }
  }
  $p = Get-Command python -ErrorAction SilentlyContinue
  if ($p -and (Python-Valido $p.Source @())) { return $p.Source }
  return $null
}
$Py = Buscar-Python
if (-not $Py -and $TieneWinget) {
  Info 'No hay Python 3.10 o posterior: instalo Python 3.12 para tu usuario con winget.'
  Progreso 'Instalando Python' 'en_curso' 1 'Instalando Python 3.12 con winget (unos minutos).'
  Ejecutar 'winget' @('install', '-e', '--id', 'Python.Python.3.12', '--scope', 'user', '--silent',
                      '--accept-package-agreements', '--accept-source-agreements') | Out-Null
  Refrescar-Path
  $Py = Buscar-Python
}
if (-not $Py) {
  Info 'Instalo un Python propio con «uv» (sin permisos de administrador).'
  $Uv = Join-Path $GaHome 'bin\uv.exe'
  if (-not (Test-Path $Uv)) {
    $env:UV_INSTALL_DIR = Join-Path $GaHome 'bin'
    $env:UV_NO_MODIFY_PATH = '1'
    Invoke-RestMethod 'https://astral.sh/uv/install.ps1' | Invoke-Expression
  }
  if ((Ejecutar $Uv @('python', 'install', '3.12')) -ne 0) { Fallo 'No se pudo instalar Python. Instálalo desde https://www.python.org y repite.' }
  $Py = Salida $Uv @('python', 'find', '3.12')
  if (-not $Py) { Fallo 'No se pudo instalar Python. Instálalo desde https://www.python.org y repite.' }
}
Ok ("Python: $Py")

# =============================================================================
Paso 'Descargando la aplicación' 2 ''
# =============================================================================
$Token = Valor 'GA_GITHUB_TOKEN' ''
$Cred = Join-Path $GaHome 'credenciales.json'
if (-not $Token -and (Test-Path $Cred)) {
  try { $Token = (Get-Content $Cred -Raw -Encoding UTF8 | ConvertFrom-Json).github_token } catch { $Token = '' }
}
$env:GIT_TERMINAL_PROMPT = '0'
if (Test-Path (Join-Path $GaDir '.git')) {
  # Ya instalada: trae la versión nueva solo si se puede sin perder nada (rama configurada, sin commits propios ni
  # cambios a mano). Lo hace el gestor de la app (solo necesita Python, no el entorno virtual).
  # (la rama: la de GA_RAMA si la has puesto; si no, la que ya tiene la instalación en config.json)
  $env:GA_GITHUB_TOKEN = $Token
  $ErrorActionPreference = 'Continue'
  $salida = & $Py (Join-Path $GaDir 'local\gestor.py') 'descargar' 2>&1
  $codigo = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  $env:GA_GITHUB_TOKEN = $null
  foreach ($l in $salida) { Info "$l" }
  if ($codigo -ne 0) { Info 'No se pudo comprobar si hay una versión nueva: sigo con la que hay.' }
} elseif ((Test-Path $GaDir) -and (Get-ChildItem $GaDir -Force | Select-Object -First 1)) {
  Fallo "$GaDir ya existe y no es una instalación de la app. Elige otra carpeta (GA_DIR) o vacíala."
} elseif ((Ejecutar $Git @('clone', '--quiet', '--branch', $Rama, $RepoUrl, $GaDir)) -eq 0) {   # público: sin token
  Ok ('Descargada en ' + $GaDir + ' (' + (Salida $Git @('-C', $GaDir, 'rev-parse', '--short', 'HEAD')) + ').')
} elseif (-not $Token) {
  Fallo "No se pudo descargar la aplicación de $RepoUrl. Revisa tu conexión a Internet y vuelve a intentarlo."
} else {
  Info 'Reintento con el token de GitHub (repositorio privado).'
  $GitAuth = @()
  if ($RepoUrl.StartsWith('https://github.com/')) {
    $basic = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("x-access-token:$Token"))
    $v = [regex]::Match((Salida $Git @('--version')), '(\d+)\.(\d+)')
    if ($v.Success -and ([int]$v.Groups[1].Value -gt 2 -or ([int]$v.Groups[1].Value -eq 2 -and [int]$v.Groups[2].Value -ge 31))) {
      # En variables de entorno (no en la línea de órdenes): otros usuarios del equipo no lo ven
      $env:GIT_CONFIG_COUNT = '1'; $env:GIT_CONFIG_KEY_0 = 'http.https://github.com/.extraheader'
      $env:GIT_CONFIG_VALUE_0 = "AUTHORIZATION: basic $basic"
    } else {
      $GitAuth = @('-c', "http.https://github.com/.extraheader=AUTHORIZATION: basic $basic")
    }
  }
  $r = Ejecutar $Git ($GitAuth + @('clone', '--quiet', '--branch', $Rama, $RepoUrl, $GaDir))
  $env:GIT_CONFIG_COUNT = $null; $env:GIT_CONFIG_KEY_0 = $null; $env:GIT_CONFIG_VALUE_0 = $null
  $GitAuth = @(); $basic = $null
  if ($r -ne 0) {
    Fallo "No se pudo descargar $($RepoUrl): revisa la conexión y que GA_GITHUB_TOKEN tenga acceso de lectura."
  }
  Ok ('Descargada en ' + $GaDir + ' (' + (Salida $Git @('-C', $GaDir, 'rev-parse', '--short', 'HEAD')) + ').')
}

# =============================================================================
Paso 'Entorno de Python y dependencias' 3 'Instalando dependencias (2-4 minutos la primera vez).'
# =============================================================================
Set-Location $GaDir
$VenvPy = Join-Path $GaDir '.venv\Scripts\python.exe'
if ((Test-Path $VenvPy) -and (Test-Path (Join-Path $GaDir '.env'))) {
  # Reinstalación: Windows no deja sustituir ficheros en uso, así que paro la web local antes de tocar las
  # dependencias (al terminar vuelve a arrancar).
  Ejecutar $VenvPy @((Join-Path $GaDir 'local\gestor.py'), 'parar') | Out-Null
}
if (-not (Python-Valido $VenvPy @())) {
  if (Test-Path '.venv') { Remove-Item -Recurse -Force '.venv' }
  if ((Ejecutar $Py @('-m', 'venv', '.venv')) -ne 0) { Fallo 'No se pudo crear el entorno virtual.' }
}
Ejecutar $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '--upgrade', 'pip') | Out-Null
if ((Ejecutar $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', 'requirements.txt')) -ne 0) {
  Fallo 'No se pudieron instalar las dependencias (revisa la conexión a Internet).'
}
Ok 'Dependencias instaladas.'

# =============================================================================
#  Pasos 4 a 8: configuración, base de datos, arranque automático, Claude Desktop y web local
# =============================================================================
$argsGestor = @((Join-Path $GaDir 'local\gestor.py'), 'instalar')
if ($env:GA_DESDE_EXTENSION) { $argsGestor += '--sin-claude-desktop' }
if ($env:GA_NO_ABRIR) { $argsGestor += '--no-abrir' }
if ($Interactivo -and (Salida $VenvPy @((Join-Path $GaDir 'local\gestor.py'), 'claude-desktop', '--esta-abierto')) -eq 'si') {
  Escribir ''
  Info 'Claude Desktop está abierto y tiene que reiniciarse para cargar la aplicación.'
  $resp = Read-Host '    ¿Lo reinicio yo ahora? Se cortará lo que esté haciendo. [S/n]'
  if ($resp -match '^\s*[nN]') { Info 'De acuerdo: ciérralo del todo y ábrelo tú al terminar.' }
  else { $argsGestor += '--reiniciar-claude' }
}
$env:GA_GITHUB_TOKEN = $Token
$code = Ejecutar $VenvPy $argsGestor
$env:GA_GITHUB_TOKEN = $null; $Token = $null
if ($code -ne 0) { Fallo 'La configuración final ha fallado.' }
# Cómo ha quedado la conexión con Claude Desktop (lo demás está en el registro)
Get-Content $Log -Tail 12 -Encoding UTF8 | Where-Object { $_ -match 'Claude Desktop' } | ForEach-Object { Write-Host "    $_" }

# Sin comillas dobles dentro del código: Windows PowerShell 5.1 se las quitaría al pasárselo a Python
$Puerto = Salida $VenvPy @('-c', "from local import comun; print(comun.leer_config().get('puerto', 8710))")
if (-not $Puerto) { $Puerto = '8710' }
Escribir ''
Escribir '  Gestión Autónomos está instalada en tu ordenador.'
Escribir ''
Escribir "     Web local:      http://127.0.0.1:$Puerto   (arranca sola al iniciar sesión)"
Escribir "     Aplicación:     $GaDir"
Escribir "     Configuración:  $GaHome\config.json   (avisos, actualizaciones)"
Escribir ''
Escribir '  SIGUIENTE PASO'
Escribir "     1. Crea tu cuenta en la página que se ha abierto (o en http://127.0.0.1:$Puerto/setup)."
Escribir '     2. En Claude Desktop (si no se ha reiniciado solo, ciérralo del todo, también en el icono junto al'
Escribir '        reloj, y ábrelo) escribe:  «Empieza con Gestión Autónomos».'
exit 0
