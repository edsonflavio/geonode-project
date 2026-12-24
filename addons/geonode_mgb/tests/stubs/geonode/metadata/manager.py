class _Manager:
    def __init__(self):
        self.handlers = {}
    def add_handler(self, name, handler):
        self.handlers[name] = handler()
metadata_manager = _Manager()
