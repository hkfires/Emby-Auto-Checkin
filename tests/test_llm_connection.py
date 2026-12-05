import base64
import json
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import httpx
from flask import Flask
from openai import AsyncOpenAI

import utils.config as config_storage
import webapp.api as api_module
from tgservice.checkin_strategies import VisionCaptchaStrategy


class LLMConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        data_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(config_storage, 'DATA_DIR', data_dir))
        self.enterContext(patch.object(config_storage, 'CONFIG_FILE', str(Path(data_dir) / 'config.json')))
        self.form = {'api_url': 'https://provider.example', 'api_key': 'test-key', 'model_name': 'vision-model'}
        config_storage.save_config({'llm_settings': self.form.copy()})
        self.static_folder = Path(__file__).resolve().parents[1] / 'webapp' / 'static'
        app = Flask(__name__, static_folder=str(self.static_folder))
        app.config.update(TESTING=True, LOGIN_DISABLED=True)
        app.register_blueprint(api_module.api, url_prefix='/api')
        self.client = app.test_client()
        self.upstream = Mock()
        self.enterContext(patch.object(api_module, 'current_user', Mock(is_authenticated=True)))
        self.enterContext(patch('utils.vision.AsyncOpenAI', side_effect=lambda **kwargs: AsyncOpenAI(
            **kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.upstream)),
        )))

    def test_legacy_settings_use_completions_and_require_exact_answer(self):
        self.assertEqual(config_storage.load_config()['llm_settings']['api_type'], 'completions')
        for model, answer, success in (('good-model', '路由器', True), ('bad-model', '答案是路由器', False)):
            with self.subTest(answer=answer):
                chunk = {'choices': [{'delta': {'content': answer}}]}
                self.upstream.return_value = httpx.Response(
                    200, headers={'content-type': 'text/event-stream'},
                    text=f'data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n',
                )
                response = self.client.post('/api/llm/test', data={**self.form, 'model_name': model})
                self.assertEqual(response.get_json()['success'], success)
                self.assertEqual(config_storage.load_config()['llm_settings']['model_name'], 'good-model')
        request = self.upstream.call_args.args[0]
        self.assertEqual(request.url.path, '/v1/chat/completions')
        body = json.loads(request.content)
        self.assertTrue(body['stream'])
        prompt, image = body['messages'][0]['content']
        self.assertIn("选项: '车', '社交平台', '路由器', '口罩'", prompt['text'])
        self.assertTrue(image['image_url']['url'].startswith('data:image/png;base64,'))

    def test_decisions_sends_photo_and_choices_in_one_request_and_saves_protocol(self):
        self.upstream.return_value = httpx.Response(200, json={'answers': [{'type': 'choice', 'choice': '路由器'}]})
        form = {**self.form, 'api_type': 'decisions'}

        response = self.client.post('/api/llm/test', data=form)

        self.assertTrue(response.get_json()['success'])
        self.upstream.assert_called_once()
        request = self.upstream.call_args.args[0]
        self.assertEqual((request.method, request.url.path), ('POST', '/v1/decisions'))
        self.assertEqual(request.headers['Authorization'], 'Bearer test-key')
        body = json.loads(request.content)
        self.assertEqual(body['model'], 'vision-model')
        self.assertNotIn('stream', body)
        image, = body['input'][0]['content']
        photo = base64.b64encode((self.static_folder / 'test_image.png').read_bytes()).decode('ascii')
        self.assertEqual(image, {'type': 'input_image', 'image_url': f'data:image/png;base64,{photo}'})
        question, = body['questions']
        self.assertEqual(question['type'], 'choice')
        self.assertEqual(question['choices'], [{'value': label} for label in ('车', '社交平台', '路由器', '口罩')])
        self.assertEqual(config_storage.load_config()['llm_settings'], form)

    def test_decisions_unsuccessful_answers_do_not_save_new_settings(self):
        for answers in ([], [{'type': 'refusal'}], [{'type': 'choice', 'choice': '不存在'}],
                        [{'type': 'choice', 'choice': '车'}]):
            with self.subTest(answers=answers):
                self.upstream.return_value = httpx.Response(200, json={'answers': answers})
                response = self.client.post('/api/llm/test', data={**self.form, 'api_type': 'decisions'})
                self.assertFalse(response.get_json()['success'])
                self.assertEqual(config_storage.load_config()['llm_settings']['api_type'], 'completions')

    def test_unknown_protocol_is_rejected_without_calling_provider(self):
        response = self.client.post('/api/llm/test', data={**self.form, 'api_type': 'responses'})
        self.assertEqual(response.status_code, 400)
        self.upstream.assert_not_called()

    async def test_checkin_uses_saved_decisions_protocol_and_never_clicks_on_refusal(self):
        config_storage.save_config({'llm_settings': {**self.form, 'api_type': 'decisions'}})
        for answer in ({'type': 'choice', 'choice': '路由器'}, {'type': 'refusal'}):
            with self.subTest(answer=answer):
                self.upstream.return_value = httpx.Response(200, json={'answers': [answer]})
                router = SimpleNamespace(text='路由器', click=AsyncMock(return_value=SimpleNamespace(message='签到成功')))
                car = SimpleNamespace(text='车', click=AsyncMock())
                message = SimpleNamespace(id=1, chat_id=42, photo=object(), buttons=[[car], [router]])
                client = MagicMock()
                conversation = client.conversation.return_value.__aenter__.return_value
                conversation.get_response.return_value = message

                async def download_photo(photo, file):
                    file.write(b'fake-jpeg')

                client.download_media = AsyncMock(side_effect=download_photo)
                strategy = VisionCaptchaStrategy(client, SimpleNamespace(id=42), logging.getLogger(__name__), 'test')
                result = await strategy.execute()

                conversation.send_message.assert_awaited_once_with('/checkin')
                request = self.upstream.call_args.args[0]
                self.assertEqual(request.url.path, '/v1/decisions')
                self.assertIn('data:image/jpeg;base64,', json.loads(request.content)['input'][0]['content'][0]['image_url'])
                car.click.assert_not_awaited()
                if answer['type'] == 'choice':
                    router.click.assert_awaited_once()
                    self.assertTrue(result['success'])
                else:
                    router.click.assert_not_awaited()
                    self.assertFalse(result['success'])
