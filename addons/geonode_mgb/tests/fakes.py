"""In-memory MGB storage for handler tests; database tests use the real model."""

from types import SimpleNamespace


class _Query:
    def __init__(self, records, key):
        self.records = records
        self.key = key

    def exists(self):
        return self.key in self.records

    def delete(self):
        return (1 if self.records.pop(self.key, None) is not None else 0, {})


class _Manager:
    def __init__(self):
        self.records = {}

    def filter(self, resource, name=None, name__in=None):
        if name__in is not None:
            return [SimpleNamespace(name=field, value=self.records[(resource.pk, field)])
                    for field in name__in if (resource.pk, field) in self.records]
        return _Query(self.records, (resource.pk, name))

    def update_or_create(self, resource, name, defaults):
        self.records[(resource.pk, name)] = defaults["value"]
        return None, True


class MGBField:
    objects = _Manager()


class _AuditManager:
    def __init__(self):
        self.records = []

    def create(self, **kwargs):
        self.records.append(kwargs)
        return SimpleNamespace(**kwargs)


class MGBAuditEvent:
    objects = _AuditManager()
