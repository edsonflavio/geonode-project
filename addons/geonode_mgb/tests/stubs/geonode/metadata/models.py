class _Manager:
    def __init__(self):
        self.records = {}
    def filter(self, resource, name):
        self.key = (resource.pk, name)
        return self
    def exists(self):
        return self.key in self.records
    def delete(self):
        return (1 if self.records.pop(self.key, None) is not None else 0, {})
    def update_or_create(self, resource, name, defaults):
        self.records[(resource.pk, name)] = defaults['value']
        return None, True
class SparseField:
    objects = _Manager()

    @classmethod
    def get_fields(cls, resource, names):
        from types import SimpleNamespace
        return [SimpleNamespace(name=name, value=cls.objects.records[(resource.pk, name)])
                for name in names if (resource.pk, name) in cls.objects.records]
