from itertools import count

from fastapi import FastAPI
from fastapi.testclient import TestClient as FastAPITestClient


_test_client_ids = count()


def isolated_test_client(app: FastAPI, **kwargs) -> FastAPITestClient:
    """Use a distinct synthetic peer IP for each test client's lifetime.

    Requests from a single client still share a rate-limit bucket, while
    separate tests model separate callers and cannot consume each other's
    process-local counters.
    """
    client_id = next(_test_client_ids)
    peer_ip = f"198.18.{(client_id >> 8) & 0xff}.{client_id & 0xff}"
    return FastAPITestClient(app, client=(peer_ip, 50000), **kwargs)
