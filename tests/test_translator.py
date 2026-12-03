import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from pyparsing import ParseBaseException

from src.main import translate


ROOT = Path(__file__).resolve().parents[1]


class TranslatorTests(unittest.TestCase):
    def test_numbers_and_multiline_comment(self):
        data = tomllib.loads(translate('/* первая\nстрока */ (def _abc 42)'))
        self.assertEqual(data, {'_abc': 42})

    def test_nested_arrays(self):
        source = '(def rows ({({1, 2}), ({3, ({4})}), ({})}))'
        self.assertEqual(
            tomllib.loads(translate(source)),
            {'rows': [[1, 2], [3, [4]], []]},
        )

    def test_postfix_operations(self):
        source = '(def base 7) (def data ({|base 2 + 5 mod() 8 max()|}))'
        self.assertEqual(tomllib.loads(translate(source))['data'], [8])

    def test_array_reference_and_standalone_values(self):
        output = translate('(def a ({1, 2})) |a| 5')
        self.assertEqual(
            tomllib.loads(output),
            {'a': [1, 2], 'result_1': [1, 2], 'result_2': 5},
        )

    def test_invalid_syntax(self):
        cases = ['(def a 0)', '(def a -1)', '(def a 01)', '(def a1 2)',
                 '(def A 2)', '(def a ({1 2}))', '/* незакрытый', '|1 2 +']
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseBaseException):
                    translate(source)

    def test_invalid_expressions(self):
        cases = ['|missing 1 +|', '|1 +|', '|1 2|', '|({1}) 1 +|',
                 '|1 4 2 mod() mod()|', '(def a 1) (def a 2)',
                 '9223372036854775808']
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    translate(source)

    def test_examples_through_cli(self):
        examples = {
            'server': {'workers': 4, 'max_workers': 8,
                       'ports': [8080, 8081, 9090]},
            'greenhouse': {'day': 24, 'checkpoints': [6, 12, 18, 3],
                           'temperatures': [[18, 22], [20, 25]]},
            'warehouse': {'rows': 12, 'columns': 8, 'longest_side': 12,
                          'shelves': [[15, 20], [10, 17]]},
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'config.toml'
            for name, result in examples.items():
                with self.subTest(name=name):
                    source = ROOT / 'examples' / f'{name}.conf'
                    completed = self.run_cli(source, output)
                    self.assertEqual(completed.returncode, 0, completed.stderr)
                    self.assertEqual(tomllib.loads(output.read_text()), result)

    def test_cli_reports_error_without_overwriting_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'broken.conf'
            output = Path(directory) / 'out.toml'
            source.write_text('(def a 0)', encoding='utf-8')
            output.write_text('a = 3\n', encoding='utf-8')
            result = self.run_cli(source, output)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('строка 1', result.stderr)
            self.assertEqual(output.read_text(), 'a = 3\n')

    def run_cli(self, source, output):
        return subprocess.run(
            [sys.executable, '-X', 'utf8', str(ROOT / 'src' / 'main.py'),
             '-i', str(source), '-o', str(output)],
            capture_output=True, encoding='utf-8', check=False,
        )
