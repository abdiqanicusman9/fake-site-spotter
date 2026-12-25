"""A small certificate log in memory, so the tests need no internet."""
import gzip
import json

from spotter.ct import TILE, tile_path

URL = "https://log.example/2027h1/"


class FakeLog:
    def __init__(self, certificates, start=1000.0, step=1.0):
        """certificates: lists of names. Each one enters the log `step` seconds after the one before."""
        self.rows = [json.dumps({"Timestamp": int((start + i * step) * 1000), "DNS": names}) for i, names in enumerate(certificates)]
        self.requests, self.trouble = [], []

    def __call__(self, url):
        self.requests.append(url)
        if self.trouble:
            problem = self.trouble.pop(0)
            if isinstance(problem, Exception):
                raise problem
            return problem, b""
        if url == URL + "checkpoint":
            return 200, f"log.example/2027h1\n{len(self.rows)}\nhash\n".encode()
        for n in range(len(self.rows) // TILE):
            if url == f"{URL}tile/names/{tile_path(n)}":
                return 200, gzip.compress("\n".join(self.rows[n * TILE:(n + 1) * TILE]).encode())
        return 404, b""
