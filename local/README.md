# Instalación local (personal) con Claude Desktop

Para instalarla: [manual paso a paso](../docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md). Guía técnica: [`docs/INSTALACION_LOCAL.md`](../docs/INSTALACION_LOCAL.md).

| Fichero | Qué es |
|---|---|
| `instalar.sh`, `instalar.ps1` | Instaladores (macOS/Linux y Windows): git y Python si faltan, descarga de GitHub, entorno, dependencias y `gestor.py instalar`. Se pueden repetir. |
| `gestor.py` | Configura `.env`, base de datos, arranque automático y Claude Desktop (`instalar`); el proceso que corre al iniciar sesión (`arrancar`: actualizaciones, web local con waitress y avisos diarios; con `--al-iniciar-sesion` abre además la web en el navegador, una vez por inicio de sesión: lo llevan los ficheros de arranque de Windows, macOS y Linux sin systemd; con systemd, una entrada aparte del escritorio ejecuta `abrir --al-iniciar-sesion`); `actualizar`, `avisos`, `estado`, `abrir`, `parar`, `desinstalar`. Solo biblioteca estándar. |
| `comun.py` | Rutas, configuración (`~/.gestion-autonomos`), git, notificaciones, navegador y `claude_desktop_config.json`. Solo biblioteca estándar. |
| `avisos.py` | Calcula los plazos que vencen en los próximos días y lanza la notificación del sistema. |
| `aviso_clic.py` | En macOS y Linux, muestra el aviso y espera al clic para abrir la web local (en Windows lo hace la propia notificación). |
| `mcp_local.py` | Servidor MCP (stdio) de Claude Desktop: las herramientas de la app como el usuario de esta instalación, `ruta_archivo`, descargas guardadas en disco, prompts y las herramientas de `herramientas_locales.py`. |
| `claude-extension/` | Extensión de Claude Desktop (MCPB): instala la app desde la conversación y hace de puente con `mcp_local.py` (o con un MCP en la nube). |
| `construir_extension.py` → `dist/gestion-autonomos.mcpb` | Empaqueta la extensión (reproducible). Ejecútalo tras cambiar la extensión o los instaladores. |

Tests: `tests/test_local.py`.
