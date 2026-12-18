"""Desktop importer facade for Elyx SDK internals."""

import importlib


class _Importer:
    def get_caller_plugin(self):
        try:
            from extera_utils.lifecycle import capture_scope
            scope = capture_scope()
            return getattr(scope, "plugin", None) if scope is not None else None
        except Exception:
            return None

    def import_module(self, name, package=None):
        return importlib.import_module(name, package)


importer = _Importer()


def setup():
    return importer


def stop():
    return None