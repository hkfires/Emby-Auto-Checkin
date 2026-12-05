import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import utils.config as config_storage


class LLMConfigValidationTests(unittest.TestCase):
    def setUp(self):
        data_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.config_file = Path(data_dir) / 'config.json'
        self.enterContext(patch.object(config_storage, 'DATA_DIR', data_dir))
        self.enterContext(patch.object(config_storage, 'CONFIG_FILE', str(self.config_file)))

    def test_invalid_llm_settings_reject_load_and_prevent_unrelated_save(self):
        for value in ([], [{'model_name': 'preserve-me'}], 'invalid-settings', None, 1, False):
            with self.subTest(value=value):
                original = json.dumps({'llm_settings': value, 'scheduler_enabled': False}).encode('utf-8')
                self.config_file.write_bytes(original)
                with patch.object(config_storage, 'save_config') as save:
                    with self.assertRaisesRegex(ValueError, 'llm_settings.*JSON'):
                        config = config_storage.load_config()
                        config['scheduler_enabled'] = True
                        config_storage.save_config(config)
                    save.assert_not_called()
                self.assertEqual(self.config_file.read_bytes(), original)

    def test_missing_llm_settings_receive_defaults_without_writing_file(self):
        original = b'{"scheduler_enabled": false}'
        self.config_file.write_bytes(original)

        config = config_storage.load_config()

        self.assertEqual(config['llm_settings'], {
            'api_type': 'completions', 'api_url': '', 'api_key': '', 'model_name': '',
        })
        self.assertEqual(self.config_file.read_bytes(), original)

    def test_missing_fields_receive_defaults_and_existing_fields_are_preserved(self):
        for settings in ({}, {'model_name': 'legacy-model'}, {'api_type': 'decisions', 'custom': 'keep-me'}):
            with self.subTest(settings=settings):
                original = json.dumps({'llm_settings': settings}).encode('utf-8')
                self.config_file.write_bytes(original)

                config = config_storage.load_config()

                expected = {'api_type': 'completions', 'api_url': '', 'api_key': '', 'model_name': ''}
                expected.update(settings)
                self.assertEqual(config['llm_settings'], expected)
                self.assertEqual(self.config_file.read_bytes(), original)

    def test_malformed_json_raises_without_saving_defaults(self):
        original = b'{"llm_settings":'
        self.config_file.write_bytes(original)
        with patch.object(config_storage, 'save_config') as save:
            with self.assertRaises(json.JSONDecodeError):
                config_storage.load_config()
            save.assert_not_called()
        self.assertEqual(self.config_file.read_bytes(), original)

    def test_missing_config_file_is_initialized_with_defaults(self):
        config = config_storage.load_config()

        self.assertEqual(config['llm_settings']['api_type'], 'completions')
        self.assertEqual(json.loads(self.config_file.read_text(encoding='utf-8')), config)
