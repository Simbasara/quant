class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.results = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, sql, params=None):
        self.connection.executed.append((sql, dict(params or {})))
        if self.connection.result_queue:
            self.results = list(self.connection.result_queue.pop(0))
        else:
            self.results = []

    def fetchall(self):
        return list(self.results)

    def fetchone(self):
        return self.results[0] if self.results else None


class FakeConnection:
    def __init__(self, result_queue=None):
        self.result_queue = list(result_queue or [])
        self.executed = []
        self.commits = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def cursor(self, *args, **kwargs):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1


class FakeConnectionFactory:
    def __init__(self, connection):
        self.connection = connection
        self.urls = []

    def __call__(self, database_url):
        self.urls.append(database_url)
        return self.connection
