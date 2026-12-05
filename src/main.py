import re
import sys

import pyparsing as p


TOML_MIN = -(2 ** 63)
TOML_MAX = 2 ** 63 - 1


def make_parser():
    name = p.Regex(r"[a-zA-Z]+(?![a-zA-Z0-9_])").set_name("имя")
    number = p.Regex(r"0[oO][0-7]+(?![0-9A-Za-z_])").set_name("восьмеричное число")
    number.set_parse_action(lambda tokens: int(tokens[0][2:], 8))
    string = p.QuotedString("'", multiline=False, unquote_results=True).set_name("строка")
    value = p.Forward().set_name("значение")

    entry = p.Group(name + p.Suppress("=") + value)
    dictionary = (
        p.Keyword("dict").suppress() - p.Suppress("(") -
        p.Optional(p.DelimitedList(entry, allow_trailing_delim=True)) -
        p.Suppress(")")
    ).set_parse_action(
        lambda tokens: [("dict", [(item[0], item[1]) for item in tokens])]
    )

    reference = (
        p.Suppress("[") - name - p.Suppress("]")
    ).set_parse_action(lambda tokens: [("ref", tokens[0])])

    value <<= number | string | reference | dictionary

    definition = (
        p.Suppress("(") - p.Keyword("define").suppress() -
        name - value - p.Suppress(")")
    ).set_parse_action(lambda tokens: [("define", tokens[0], tokens[1])])

    program = p.ZeroOrMore(definition) - dictionary - p.StringEnd()
    program.ignore(p.Regex(r"--[^\r\n]*"))
    program.ignore(p.Regex(r"\{\{!(?s:.*?)\}\}"))
    return program


def evaluate(value, constants):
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
    escaped = []
    replacements = {
        "\\": "\\\\",
        '"': '\\"',
        "\b": "\\b",
        "\t": "\\t",
        "\n": "\\n",
        "\f": "\\f",
        "\r": "\\r",
    }
    for char in value:
        if char in replacements:
            escaped.append(replacements[char])
        elif ord(char) < 0x20 or ord(char) == 0x7f:
            escaped.append(f"\\u{ord(char):04X}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def toml_value(value):
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, int):
        if not TOML_MIN <= value <= TOML_MAX:
            raise ValueError(f"Число вне диапазона целых TOML: {value}")
        return str(value)
    raise ValueError(f"Неподдерживаемое значение: {value!r}")


def to_toml(configuration):
    lines = []

    def write_table(table, path):
        if path:
            if lines:
                lines.append("")
            lines.append(f"[{'.'.join(path)}]")
        for key, value in table.items():
            if not isinstance(value, dict):
                lines.append(f"{key} = {toml_value(value)}")
        for key, value in table.items():
            if isinstance(value, dict):
                write_table(value, path + [key])

    write_table(configuration, [])
    return "\n".join(lines) + ("\n" if lines else "")


def translate(source):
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
    try:
        source = sys.stdin.read()
        sys.stdout.write(translate(source))
    except p.ParseBaseException as error:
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
