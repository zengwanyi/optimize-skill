"""Offline Responses transport and tool-result continuation checks."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skilltrain import openai_backend as backend


def response(output, status='completed'):
    return io.BytesIO(json.dumps({'id':'resp_test', 'model':'deepseek-flash',
                                 'status':status, 'output':output}).encode())


def text_item(text):
    return {'type':'message', 'role':'assistant', 'status':'completed',
            'content':[{'type':'output_text','text':text}]}


class ResponsesTests(unittest.TestCase):
    def test_disabled_thinking_is_transmitted_for_both_protocols(self):
        for wire in ('responses', 'chat/completions'):
            with self.subTest(wire=wire), patch.dict(os.environ, {'SKILLTRAIN_WIRE_API':wire, 'SKILLTRAIN_THINKING':'disabled'}):
                body = response([text_item('OK')]) if wire == 'responses' else io.BytesIO(json.dumps({'choices':[{'message':{'content':'OK'}}]}).encode())
                with patch.object(backend.urllib.request,'urlopen',return_value=body) as send:
                    backend.text('test','deepseek-flash',60)
                payload=json.loads(send.call_args.args[0].data)
                if wire=='responses':self.assertEqual(payload['reasoning'],{'effort':'none'})
                else:self.assertEqual(payload['thinking'],{'type':'disabled'})

    def setUp(self):
        env=patch.dict(os.environ, {'OPENAI_API_KEY':'fake-test-key',
                       'OPENAI_BASE_URL':'https://example.invalid/v1',
                       'SKILLTRAIN_WIRE_API':'responses'})
        env.start();self.addCleanup(env.stop)

    def test_text_endpoint_and_no_remote_storage(self):
        with patch.object(backend.urllib.request,'urlopen',return_value=response([text_item('OK')])) as send:
            self.assertEqual(backend.text('test','deepseek-flash',60),'OK')
        request=send.call_args.args[0]
        self.assertEqual(request.full_url,'https://example.invalid/v1/responses')
        payload=json.loads(request.data)
        self.assertFalse(payload['store'])
        self.assertEqual(payload['model'],'deepseek-flash')
        self.assertNotIn('messages',payload)

    def test_incomplete_response_rejected(self):
        with patch.object(backend.urllib.request,'urlopen',return_value=response([text_item('partial')],'incomplete')):
            with self.assertRaisesRegex(RuntimeError,'not completed'):
                backend.text('test','deepseek-flash',60)

    def test_full_agent_roundtrip_preserves_reasoning_and_call_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'result.txt'
            reasoning={'type':'reasoning','id':'rs_1','summary':[], 'encrypted_content':'opaque'}
            function={'type':'function_call','id':'item_1','call_id':'call_1', 'name':'Write',
                      'arguments':json.dumps({'file_path':str(target),'content':'success'})}
            payloads=[]
            def send(req,timeout):
                payload=json.loads(req.data);payloads.append(payload)
                self.assertFalse(payload['store'])
                self.assertTrue(all(t['type']=='function' and 'function' not in t for t in payload['tools']))
                if len(payloads)==1:return response([reasoning,function])
                self.assertIn(reasoning,payload['input'])
                self.assertIn(function,payload['input'])
                outputs=[item for item in payload['input'] if item.get('type')=='function_call_output']
                self.assertEqual(outputs,[{'type':'function_call_output','call_id':'call_1','output':'Written.'}])
                self.assertNotIn('previous_response_id',payload)
                return response([text_item('done')])
            with patch.object(backend.urllib.request,'urlopen',side_effect=send):
                self.assertEqual(backend.agent('write the file','deepseek-flash',60,root,root/'trace.jsonl',
                                 read_roots=[root],write_paths=[target]),0)
            self.assertEqual(target.read_text(),'success')
            self.assertEqual(len(payloads),2)

    def test_empty_or_refused_output_rejected(self):
        with self.assertRaises(RuntimeError):backend.responses_message({'status':'completed','output':[]})
        refused={'type':'message','content':[{'type':'refusal','refusal':'no'}]}
        with self.assertRaises(RuntimeError):backend.responses_message({'status':'completed','output':[refused]})

    def test_unknown_protocol_never_sends_request(self):
        with patch.dict(os.environ,{'SKILLTRAIN_WIRE_API':'invalid'}):
            with patch.object(backend.urllib.request,'urlopen') as send:
                with self.assertRaises(ValueError):backend.text('test','deepseek-flash',60)
                send.assert_not_called()


if __name__=='__main__':unittest.main()
