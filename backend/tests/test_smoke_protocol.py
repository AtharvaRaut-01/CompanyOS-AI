"""Exercise the live smoke's SDK serialization and DB operations without network."""
import json
import os
import re
import sys
from unittest.mock import patch

import httpx
import pytest
from google import genai
from evaluation import live_smoke


@pytest.mark.skipif(not os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL"), reason="dedicated test database required")
def test_smoke_protocol_with_in_memory_transport():
    requests = []
    original = genai.Client

    def respond(request):
        requests.append(request.url.path)
        if request.url.path.endswith(":batchEmbedContents"):
            body = {"embeddings": [{"values": [0.125] * 768}]}
        else:
            prompt = json.loads(request.content)["contents"][0]["parts"][0]["text"]
            assert "Private synthetic marker" not in prompt
            match = re.search(r'"source_id": "([^"]+)"', prompt)
            supported = "crate's weight" not in prompt
            generated = {"answer": "Elm" if supported else "Insufficient evidence",
                         "citation_ids": [match[1]] if supported else []}
            body = {"candidates": [{"content": {"parts": [{"text": json.dumps(generated)}]}}]}
        return httpx.Response(200, json=body)

    def local_client(**kwargs):
        kwargs["http_options"].client_args["transport"] = httpx.MockTransport(respond)
        return original(**kwargs)

    with patch.dict(os.environ, GEMINI_API_KEY="offline-fixture"), patch.object(sys, "argv", ["smoke", "--approved-four-calls"]), patch.object(genai, "Client", local_client):
        live_smoke.main()
    assert [path.split(":")[-1] for path in requests] == ["batchEmbedContents"] * 2 + ["generateContent"] * 2
