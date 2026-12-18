"""Desktop install dialog facade for Elyx SDK internals."""


class InstallAlert:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    def show(self, *args, **kwargs):
        return self

    def dismiss(self):
        return None