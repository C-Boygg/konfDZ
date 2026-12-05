"""Тесты парсера учебного конфигурационного языка и CLI."""

import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

from pyparsing import ParseBaseException

from src.main import translate


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_CONFIGS = {
    "server": {
        "host": "0.0.0.0",
        "port": 5432,
        "workers": 4,
        "logging": {
            "level": "INFO",
            "file": "/var/log/app.log",
        },
        "database": {
            "host": "127.0.0.1",
            "port": 5432,
            "name": "application",
        },
    },
    "greenhouse": {
        "location": "North greenhouse",
        "controller": {
            "address": "192.168.1.20",
            "sampleinterval": 10,
        },
        "zones": {
            "seedlings": {
                "targettemperature": 22,
                "wateringinterval": 12,
                "mode": "automatic",
            },
            "tomatoes": {
                "targettemperature": 28,
                "wateringinterval": 8,
                "mode": "manual",
            },
        },
    },
    "warehouse": {
        "warehouse": "Central warehouse",
        "capacity": 80,
        "aisles": 12,
        "address": {
            "city": "Moscow",
            "street": "Industrialnaya",
        },
        "inventory": {
            "electronics": {"aisle": 3, "section": "A"},
            "furniture": {"aisle": 7, "section": "C"},
        },
    },
}


class TranslatorTests(unittest.TestCase):
    """Проверяет грамматику, вычисление констант и интерфейс CLI."""

    def test_octal_numbers(self):
        """Проверяет восьмеричные числа с разным регистром префикса."""
        source = "dict(lower = 0o10, upper = 0O17)"
        result = tomllib.loads(translate(source))
        self.assertEqual(result, {"lower": 8, "upper": 15})

    def test_strings_and_comments(self):
        """Проверяет строки и комментарии обоих видов."""
        source = """-- однострочный комментарий
{{!
многострочный
комментарий
}}
dict(
    message = 'Привет, "мир"',
    marker = 'a -- b {{! это часть строки }}'
) -- комментарий в конце строки
"""
        result = tomllib.loads(translate(source))
        self.assertEqual(result, {
            "message": 'Привет, "мир"',
            "marker": "a -- b {{! это часть строки }}",
        })

    def test_nested_dictionaries(self):
        """Проверяет словари с несколькими уровнями вложенности."""
        source = """
(define PORT 0o17500)
(define CONNECTION dict(host = 'localhost', port = [PORT]))
dict(
    service = dict(name = 'api', connection = [CONNECTION]),
    backup = dict(port = 0O1)
)
"""
        expected = {
            "service": {
                "name": "api",
                "connection": {"host": "localhost", "port": 8000},
            },
            "backup": {"port": 1},
        }
        self.assertEqual(tomllib.loads(translate(source)), expected)

    def test_constants_are_compile_time_only(self):
        """Проверяет последовательное объявление и подстановку констант."""
        source = (
            "(define BASE 0o10) (define NEXT [BASE]) "
            "dict(first = [BASE], second = [NEXT])"
        )
        result = tomllib.loads(translate(source))
        self.assertEqual(result, {"first": 8, "second": 8})

    def test_empty_dictionaries(self):
        """Проверяет пустой корневой и вложенный словари."""
        self.assertEqual(tomllib.loads(translate("dict()")), {})
        source = "dict(empty = dict())"
        self.assertEqual(tomllib.loads(translate(source)), {"empty": {}})

    def test_comments_inside_nested_dictionary(self):
        """Проверяет комментарии внутри вложенных словарей."""
        source = """dict(
            first = 0o1, -- first value
            second = dict(
                {{! nested comment }}
                value = 0o2
            )
        )"""
        expected = {"first": 1, "second": {"value": 2}}
        self.assertEqual(tomllib.loads(translate(source)), expected)

    def test_syntax_errors(self):
        """Проверяет отклонение некорректного синтаксиса."""
        cases = [
            "dict(value = 10)",
            "dict(value = 0o8)",
            "dict(value = 0o)",
            "dict(value = 'unterminated)",
            "dict(bad_name = 'x')",
            "dict(key2 = 'x')",
            "(define X 0o1) dict(value = [X]",
            "dict(value = 'x') {{! incomplete",
            "dict(value = 'x') dict(other = 'y')",
        ]
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseBaseException):
                    translate(source)

    def test_semantic_errors(self):
        """Проверяет ошибки ссылок, повторных объявлений и ключей."""
        cases = [
            "dict(value = [UNKNOWN])",
            "(define X 0o1) (define X 0o2) dict(value = [X])",
            "dict(value = 0o1, value = 0o2)",
            "dict(value = 0o10000000000000000000000)",
        ]
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    translate(source)

    def test_three_examples_through_cli(self):
        """Проверяет трансляцию трёх предметных примеров через CLI."""
        for name, expected in EXPECTED_CONFIGS.items():
            with self.subTest(name=name):
                source = self.read_example(name)
                completed = self.run_cli(source)
                self.assert_cli_success(completed, expected)

    def read_example(self, name):
        """Читает исходный файл примера в UTF-8."""
        path = ROOT / "examples" / f"{name}.conf"
        return path.read_text(encoding="utf-8")

    def assert_cli_success(self, completed, expected):
        """Проверяет код завершения CLI и полученный TOML."""
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(tomllib.loads(completed.stdout), expected)

    def test_cli_reports_syntax_error_to_stderr(self):
        """Проверяет сообщение об ошибке и пустой стандартный вывод."""
        completed = self.run_cli("dict(value = 0o8)")
        self.assertNotEqual(completed.returncode, 0)
        self.assertEqual(completed.stdout, "")
        self.assertIn("Синтаксическая ошибка", completed.stderr)
        self.assertIn("строка", completed.stderr)

    def run_cli(self, source):
        """Запускает CLI с переданной строкой на стандартном вводе."""
        command = [
            sys.executable,
            "-X",
            "utf8",
            str(ROOT / "src" / "main.py"),
        ]
        return subprocess.run(
            command,
            input=source,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )


if __name__ == "__main__":
    unittest.main()
