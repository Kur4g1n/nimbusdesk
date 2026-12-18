import io
import json
import unittest
from unittest.mock import patch

from backend.llm import client as llm
from deploy import runner_index


class ProviderTests(unittest.TestCase):
    def ask(self, body, **env):
        trace = {"llm": []}
        out = []
        opts = dict(
            PROVIDER="openai",
            LLM_API_KEY="mock",
            LLM_MODEL="test",
            ALLOW_PAID="approved",
            LLM_BASE_URL="https://example.invalid/v1",
            **env,
        )
        with (
            patch.dict("os.environ", opts, clear=True),
            patch("backend.llm.client.post", return_value=io.BytesIO(body)) as post,
        ):
            llm.generate("test", trace, llm.now(), out.append)
        return "".join(out), trace, post.call_args.args

    def test_responses(self):
        text, tr, args = self.ask(
            b'data: {"type":"response.output_text.delta","delta":"OK"}\n'
            b'data: {"type":"response.completed","response":{"usage":{"input_tokens":5,"output_tokens":2}}}\n',
            LLM_API="responses",
        )
        self.assertEqual(text, "OK")
        self.assertTrue(args[0].endswith("/v1/responses"))
        self.assertEqual(tr["llm"][0]["input"], 5)
        self.assertFalse(args[1]["store"])

    def test_json_chat(self):
        text, tr, args = self.ask(
            b'{"choices":[{"message":{"content":"OK"}}]}',
            LLM_STREAM="false",
            LLM_TOKEN_FIELD="max_completion_tokens",
            LLM_AUTH="none",
        )
        self.assertEqual(text, "OK")
        self.assertIsNone(args[2])
        self.assertIn("max_completion_tokens", args[1])

    def test_cache(self):
        raw = runner_index.CORPUS.read_bytes()
        blob, cache, _ = runner_index.build(raw, {})
        with patch("deploy.runner_index.embed", wraps=runner_index.embed) as encode:
            self.assertEqual(runner_index.build(raw, cache)[0], blob)
            self.assertEqual(encode.call_count, 0)
            lines = raw.splitlines()
            doc = json.loads(lines[0])
            doc["text"] += " Test"
            lines[0] = json.dumps(doc).encode()
            runner_index.build(b"\n".join(lines), cache)
            self.assertEqual(encode.call_count, 1)

    def test_conversion(self):
        body = b'{"choices":[{"message":{"content":"OK"}}],"usage":{"cost":0.2}}'
        for rate, expected in [("100", 0.002), ("1", 0.2), ("0.5", 0.4)]:
            _, trace, _ = self.ask(body, LLM_STREAM="false", CURRENCY_RATE=rate)
            self.assertEqual(trace["llm"][0]["usd"], expected)
        for rate in ("0", "-1", "nan", "inf"):
            with self.assertRaises(ValueError):
                self.ask(body, LLM_STREAM="false", CURRENCY_RATE=rate)

    def test_stream_cost(self):
        body = b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: {"usage":{"cost":0.004}}\n\ndata: [DONE]\n'
        _, trace, _ = self.ask(body, CURRENCY_RATE="80")
        self.assertEqual(trace["llm"][0]["usd"], 0.00005)
