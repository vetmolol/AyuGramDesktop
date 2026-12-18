"""Desktop Elyx engine lifecycle facade."""

from elyxcore import ElyxEngine
from elyxcore._dev_server import ElyxDevServer
from elyxcore._importer import setup as setup_importer, stop as stop_importer

engine = None


def _setup():
    global engine
    if engine is None:
        setup_importer()
        engine = getattr(ElyxEngine, "instance", None)
        if engine is None:
            engine = ElyxEngine.new_instance()
            engine.init(None, True)
        ElyxDevServer.setup()
    return engine


def _stop():
    global engine
    current, engine = engine, None
    if current is not None:
        shutdown = getattr(current, "shutdown", None)
        if callable(shutdown):
            shutdown(None)
    ElyxDevServer.teardown()
    stop_importer()
