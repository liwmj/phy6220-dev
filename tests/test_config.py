"""config.py 的配置优先级测试（不依赖硬件）。"""
import importlib.util
import os
import shutil
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONFIG_SRC = REPO / 'tools' / 'flasher' / 'config.py'


def load_config(root, env=None):
    """把 config.py 复制到临时仓库结构中加载，隔离真实 .env 与串口。"""
    flasher = Path(root) / 'tools' / 'flasher'
    flasher.mkdir(parents=True, exist_ok=True)
    shutil.copy(CONFIG_SRC, flasher / 'config.py')

    saved = {k: os.environ.get(k) for k in ('SERIAL_PORT', 'SERIAL_BAUD')}
    for k in saved:
        os.environ.pop(k, None)
    os.environ.update(env or {})
    try:
        spec = importlib.util.spec_from_file_location(
            'config_%s' % id(root), flasher / 'config.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='phy6220_cfg_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_env(self, text):
        (Path(self.tmp) / '.env').write_text(text, encoding='utf-8')

    def test_dotenv_used_when_no_env_var(self):
        self.write_env('SERIAL_PORT=/dev/cu.usbserial-AAA\nSERIAL_BAUD=921600\n')
        mod = load_config(self.tmp)
        self.assertEqual(mod.SERIAL_PORT, '/dev/cu.usbserial-AAA')
        self.assertEqual(mod.SERIAL_BAUD, 921600)

    def test_exported_env_wins_over_dotenv(self):
        self.write_env('SERIAL_PORT=/dev/cu.usbserial-AAA\n')
        mod = load_config(self.tmp, env={'SERIAL_PORT': '/dev/ttyUSB9'})
        self.assertEqual(mod.SERIAL_PORT, '/dev/ttyUSB9')

    def test_dotenv_comments_quotes_and_home(self):
        self.write_env(
            '# comment\n'
            'SERIAL_PORT="$HOME/dev/ttyTEST"\n'
            'SERIAL_BAUD=115200\n')
        mod = load_config(self.tmp)
        self.assertEqual(mod.SERIAL_PORT, os.path.expanduser('~/dev/ttyTEST'))
        self.assertEqual(mod.SERIAL_BAUD, 115200)

    def test_baud_default(self):
        mod = load_config(self.tmp)
        self.assertEqual(mod.SERIAL_BAUD, 115200)


if __name__ == '__main__':
    unittest.main()