import argparse
import sys
from pathlib import Path

import pyparsing as p


TOML_MIN = -(2 ** 63)
TOML_MAX = 2 ** 63 - 1
OPERATORS = {
    "+": lambda a, b: a + b,
    "max()": max,
    "mod()": lambda a, b: a % b,
}


def node(kind, parser):
    return p.Group(parser).set_parse_action(
        lambda tokens: [(kind, list(tokens[0]))]
    )


def make_parser():
    name = p.Regex(r"[a-z_]+(?![a-z_0-9])").set_name("имя")
    number = p.Regex(r"[1-9][0-9]*(?![0-9_a-z])").set_name("число")
    number.set_parse_action(lambda tokens: int(tokens[0]))
    value = p.Forward().set_name("значение")
    array = node(
        "array",
        p.Suppress("({") - p.Optional(p.DelimitedList(value))
        + p.Suppress("})"),
    )
    reference = name.copy().set_parse_action(
        lambda tokens: [("name", tokens[0])]
    )
    operator = p.one_of(list(OPERATORS)).set_parse_action(
        lambda tokens: [("op", tokens[0])]
    )
    expression = node(
        "expression",
        p.Suppress("|") - p.OneOrMore(operator | number | array | reference)
        + p.Suppress("|"),
    )
    value <<= number | array | expression
    declaration = node(
        "def",
        (p.Suppress("(") + p.Keyword("def").suppress()) - name + value
        + p.Suppress(")"),
    )
    return p.ZeroOrMore(declaration | value).ignore(p.c_style_comment)


def apply_operator(stack, operator):
    if len(stack) < 2:
        raise ValueError(f"{operator}: нужно два операнда")
    right, left = stack.pop(), stack.pop()
    if not isinstance(left, int) or not isinstance(right, int):
        raise ValueError(f"{operator}: операнды должны быть числами")
    if operator == "mod()" and not right:
        raise ValueError("Остаток от деления на ноль")
    stack.append(OPERATORS[operator](left, right))


def calculate(parts, constants):
    stack = []
    for part in parts:
        if isinstance(part, tuple) and part[0] == "op":
            apply_operator(stack, part[1])
        else:
            stack.append(evaluate(part, constants))
    if len(stack) != 1:
        raise ValueError("В выражении должно остаться одно значение")
    return stack[0]


def evaluate(value, constants):
    if isinstance(value, int):
        return value
    kind, parts = value
    if kind == "array":
        return [evaluate(item, constants) for item in parts]
    if kind == "name":
        if parts not in constants:
            raise ValueError(f"Неизвестная константа: {parts}")
        return constants[parts]
    return calculate(parts, constants)


def toml_value(value):
    if isinstance(value, list):
        return "[" + ", ".join(map(toml_value, value)) + "]"
    if not TOML_MIN <= value <= TOML_MAX:
        raise ValueError(f"Число вне диапазона целых TOML: {value}")
    return str(value)


def translate(source):
    constants = {}
    output = {}
    result_number = 0
    for statement in make_parser().parse_string(source, parse_all=True):
        if isinstance(statement, tuple) and statement[0] == "def":
            name, value = statement[1]
            if name in constants:
                raise ValueError(f"Повторное объявление: {name}")
            constants[name] = evaluate(value, constants)
            output[name] = constants[name]
        else:
            result_number += 1
            output[f"result_{result_number}"] = evaluate(statement, constants)
    return "".join(
        f"{name} = {toml_value(value)}\n" for name, value in output.items()
    )


def main():
    parser = argparse.ArgumentParser(description="Конвертер в TOML, вариант 15")
    parser.add_argument("-i", "--input", required=True, type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        source = args.input.read_text(encoding="utf-8-sig")
        result = translate(source)
        args.output.write_text(result, encoding="utf-8")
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
