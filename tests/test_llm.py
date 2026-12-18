import io
from unittest.mock import patch

from backend.llm import client as llm
from tests.support import ServiceCase


class Generation(ServiceCase):
    def test_router_locked(self):
        with (
            patch.dict(
                "os.environ",
                PROVIDER="openai",
                LLM_BASE_URL="https://example.invalid/v1",
                ALLOW_PAID="disabled",
            ),
            patch("backend.llm.client.post") as fake,
        ):
            with self.assertRaises(PermissionError):
                llm.generate("test", {"llm": []}, llm.now(), print)
            fake.assert_not_called()

    def test_router_stream(self):
        stream = io.BytesIO(
            b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\n'
            b'data: {"usage":{"prompt_tokens":10,"completion_tokens":3}}\n\ndata: [DONE]\n'
        )
        trace = {"llm": []}
        out = []
        with (
            patch.dict(
                "os.environ",
                PROVIDER="openai",
                LLM_BASE_URL="https://example.invalid/v1",
                ALLOW_PAID="approved",
                LLM_MODEL="mock",
                LLM_API_KEY="fixture-only",
            ),
            patch("backend.llm.client.post", return_value=stream),
        ):
            llm.generate("test", trace, llm.now(), out.append)
        self.assertEqual(out, ["OK"])
        self.assertIsNone(trace["llm"][0]["cost"])
        self.assertNotIn("fixture-only", str(trace))
