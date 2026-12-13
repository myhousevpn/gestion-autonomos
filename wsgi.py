"""WSGI entry point.

En PythonAnywhere, el fichero WSGI de tu web app (Web → WSGI configuration file)
debe contener algo como:

    import sys
    path = "/home/TU_USUARIO/gestion-autonomos"
    if path not in sys.path:
        sys.path.insert(0, path)
    from wsgi import application  # noqa

Las variables de entorno se cargan desde el fichero .env del proyecto.
"""
from app import create_app

application = create_app()
app = application  # `flask --app wsgi run` también funciona

if __name__ == "__main__":
    app.run()
