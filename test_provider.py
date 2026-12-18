import io
import json
import unittest
from unittest.mock import patch

import agent
import runner_index


class ProviderTests(unittest.TestCase):
    def ask(self, body, **env):
        trace={'llm':[]}
        out=[]
        opts=dict(PROVIDER='openai',LLM_API_KEY='mock',LLM_MODEL='test',ALLOW_PAID='approved',
                  LLM_BASE_URL='https://example.invalid/v1',**env)
        with patch.dict('os.environ',opts,clear=True), patch('agent.post',return_value=io.BytesIO(body)) as post:
            agent.generate('test',trace,agent.now(),out.append)
        return ''.join(out),trace,post.call_args.args

    def test_responses(self):
        text,tr,args=self.ask(b'data: {"type":"response.output_text.delta","delta":"OK"}\n'
                              b'data: {"type":"response.completed","response":{"usage":{"input_tokens":5,"output_tokens":2}}}\n',
                              LLM_API='responses')
        self.assertEqual(text,'OK')
        self.assertTrue(args[0].endswith('/v1/responses'))
        self.assertEqual(tr['llm'][0]['input'],5)
        self.assertFalse(args[1]['store'])

    def test_json_chat(self):
        text,tr,args=self.ask(b'{"choices":[{"message":{"content":"OK"}}]}',
            LLM_STREAM='false',LLM_TOKEN_FIELD='max_completion_tokens',LLM_AUTH='none')
        self.assertEqual(text,'OK')
        self.assertIsNone(args[2])
        self.assertIn('max_completion_tokens',args[1])

    def test_cache(self):
        raw=runner_index.CORPUS.read_bytes()
        blob,cache,_=runner_index.build(raw,{})
        with patch('runner_index.embed',wraps=runner_index.embed) as encode:
            self.assertEqual(runner_index.build(raw,cache)[0],blob)
            self.assertEqual(encode.call_count,0)
            lines=raw.splitlines()
            doc=json.loads(lines[0])
            doc['text']+=' Test'
            lines[0]=json.dumps(doc).encode()
            runner_index.build(b'\n'.join(lines),cache)
            self.assertEqual(encode.call_count,1)

    def test_optional_provider_cost(self):
        body=b'{"choices":[{"message":{"content":"OK"}}],"usage":{"prompt_tokens":5,"completion_tokens":2,"cost":0.003}}'
        _,trace,_=self.ask(body,LLM_STREAM='false',LLM_CURRENCY='RUB')
        call=trace['llm'][0]
        self.assertEqual((call['currency'],call['cost']),('RUB',0.003))

    def test_conversion(self):
        body=b'{"choices":[{"message":{"content":"OK"}}],"usage":{"cost":0.2}}'
        for cur,target,expected in [('USD','RUB',20),('RUB','USD',.002)]:
            _,trace,_=self.ask(body,LLM_STREAM='false',LLM_CURRENCY=cur,USD_RUB_RATE='100')
            self.assertEqual(trace['llm'][0]['converted'],dict(currency=target,cost=expected))
        with self.assertRaises(ValueError):
            self.ask(body,LLM_STREAM='false',USD_RUB_RATE='0')
