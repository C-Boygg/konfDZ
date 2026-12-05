"""Парсер учебного конфигурационного языка и генератор TOML."""

import sys

import pyparsing as pp


TOML_INTEGER_BITS = 64
TOML_MIN = -(2 ** (TOML_INTEGER_BITS - 1))
TOML_MAX = 2 ** (TOML_INTEGER_BITS - 1) - 1
CONTROL_CHAR_MAX = 0x1F
DELETE_CHAR_CODE = 0x7F


def make_parser():
    """Создаёт грамматику входного конфигурационного языка."""
    name = pp.Regex(r"[a-zA-Z]+(?![a-zA-Z0-9_])").set_name("имя")
    number = pp.Regex(
        r"0[oO][0-7]+(?![0-9A-Za-z_])"
    ).set_name("восьмеричное число")
    number.set_parse_action(lambda tokens: int(tokens[0][2:], 8))
    string = pp.QuotedString(
        "'", multiline=False, unquote_results=True
    ).set_name("строка")
    value = pp.Forward().set_name("значение")
    entry = pp.Group(name + pp.Suppress("=") + value)
    dictionary = (
        pp.Keyword("dict").suppress() - pp.Suppress("(") -
        pp.Optional(pp.DelimitedList(entry, allow_trailing_delim=True)) -
        pp.Suppress(")")
    ).set_parse_action(
        lambda tokens: [
            ("dict", [(item[0], item[1]) for item in tokens])
        ]
    )
    reference = (
        pp.Suppress("[") - name - pp.Suppress("]")
    ).set_parse_action(lambda tokens: [("ref", tokens[0])])

    value <<= number | string | reference | dictionary
    definition = (
        pp.Suppress("(") - pp.Keyword("define").suppress() -
        name - value - pp.Suppress(")")
    ).set_parse_action(
        lambda tokens: [("define", tokens[0], tokens[1])]
    )

    program = pp.ZeroOrMore(definition) - dictionary - pp.StringEnd()
    program.ignore(pp.Regex(r"--[^\r\n]*"))
    program.ignore(pp.Regex(r"\{\{!(?s:.*?)\}\}"))
    return program


def evaluate(value, constants):
    """Вычисляет значение, раскрывая ссылки на ранее объявленные константы."""
    if not isinstance(value, tuple):
        return value

    kind, data = value
    if kind == "ref":
        if data not in constants:
            raise ValueError(f"Неизвестная константа: {data}")
        return constants[data]

    result = {}
    for key, item in data:
        if key in result:
            raise ValueError(f"Повторный ключ словаря: {key}")
        result[key] = evaluate(item, constants)
    return result


def toml_string(value):
    """Экранирует строку для записи в базовом синтаксисе TOML."""
    replacements = {
        "\\": "\\\\",
        '"': '\\"',
        "\b": "\\b",
        "\t": "\\t",
        "\n": "\\n",
        "\f": "\\f",
        "\r": "\\r",
    }
    escaped = []
    for char in value:
        if char in replacements:
            escaped.append(replacements[char])
        elif ord(char) <= CONTROL_CHAR_MAX or ord(char) == DELETE_CHAR_CODE:
            escaped.append(f"\\u{ord(char):04X}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def toml_value(value):
    """Преобразует поддерживаемое значение в TOML-литерал."""
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, int):
        if not TOML_MIN <= value <= TOML_MAX:
            raise ValueError(f"Число вне диапазона целых TOML: {value}")
        return str(value)
    raise ValueError(f"Неподдерживаемое значение: {value!r}")


def write_table(table, path, lines):
    """Добавляет значения таблицы и рекурсивно записывает вложенные таблицы."""
    if path:
        if lines:
            lines.append("")
        lines.append(f"[{'.'.join(path)}]")
    for key, value in table.items():
        if not isinstance(value, dict):
            lines.append(f"{key} = {toml_value(value)}")
    for key, value in table.items():
        if isinstance(value, dict):
            write_table(value, path + [key], lines)


def to_toml(configuration):
    """Сериализует словарь конфигурации в TOML."""
    lines = []
    write_table(configuration, [], lines)
    return "\n".join(lines) + ("\n" if lines else "")


def translate(source):
    """Разбирает исходный текст и возвращает TOML-представление."""
    statements = make_parser().parse_string(source, parse_all=True)
    constants = {}
    configuration = None

    for statement in statements:
        if statement[0] == "define":
            _, name, value = statement
            if name in constants:
                raise ValueError(f"Повторное объявление константы: {name}")
            constants[name] = evaluate(value, constants)
        else:
            configuration = evaluate(statement, constants)

    if configuration is None:
        raise ValueError("Не найден корневой словарь dict(...)")
    return to_toml(configuration)


def main():
    """Читает конфигурацию из stdin и печатает TOML в stdout."""
    try:
        source = sys.stdin.read()
        sys.stdout.write(translate(source))
    except pp.ParseBaseException as error:
        print(
            f"Синтаксическая ошибка: строка {error.lineno}, "
            f"столбец {error.col}: {error.msg}",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, RecursionError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
