"""Safe desktop facade for the Elyx development server."""


class ElyxDevServer:
    _running = False

    @classmethod
    def setup(cls, *args, **kwargs):
        cls._running = True
        return None

    @classmethod
    def teardown(cls):
        cls._running = False

    @classmethod
    def is_running(cls):
        return cls._running