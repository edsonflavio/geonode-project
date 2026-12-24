"""Minimal GeoNode sparse handler boundary for addon unit tests."""
class SparseFieldRegistry:
    def __init__(self):
        self.sparse_fields = {}
    def register(self, name, schema):
        self.sparse_fields[name] = {"schema": schema, "after": None, "init_func": None}
    def fields(self):
        return self.sparse_fields
sparse_field_registry = SparseFieldRegistry()
class SparseHandler:
    def __init__(self, registry=None):
        self.registry = registry or sparse_field_registry
    def _recurse_localization(self, context, schema, lang, field_name=None):
        return None
    def _set_error(self, errors, path, message):
        errors["/".join(path)] = message
