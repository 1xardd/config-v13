"""Транслятор учебного конфигурационного языка в XML."""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from lark import Lark, Tree, Token, LarkError


GRAMMAR = r"""
start: (declaration | value)+

declaration: NAME ":" value

?value: number
      | string
      | array
      | dictionary
      | const_expr

number: NUMBER
string: STRING

array: "<<" (value ("," value)*)? ">>"

dictionary: "@{" entry* "}"
entry: NAME "=" value ";"

const_expr: "!" "(" expr_token* ")"
?expr_token: NUMBER | NAME | PLUS | MINUS | MUL

PLUS: "+"
MINUS: "-"
MUL: "*"

NAME: /[a-zA-Z][_a-zA-Z0-9]*/
NUMBER: /[+-]?\d+(\.\d+)?/
STRING: /"(\\.|[^"\\])*"/
COMMENT: /\|#[\s\S]*?#\|/

%import common.WS
%ignore WS
%ignore COMMENT
"""

PARSER = Lark(
    GRAMMAR, parser="earley", propagate_positions=True
)

ZERO = Decimal("0")
EXPECTED_STACK_SIZE = 1


class TranslationError(Exception):
    """Ошибка трансляции конфигурации."""


def _parse_number(text: str) -> Decimal:
    """Переводит текст числа в Decimal."""
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise TranslationError(
            f"Некорректное число: {text}"
        ) from exc


def _decode_string(text: str) -> str:
    """Декодирует строковый литерал."""
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise TranslationError(
            f"Некорректная строка: {text}"
        ) from exc


def _name_and_value(node: Tree):
    """Извлекает имя и узел значения."""
    name = None
    value_node = None
    for child in node.children:
        if isinstance(child, Token) and child.type == "NAME":
            name = str(child)
        elif isinstance(child, Tree):
            value_node = child
    if name is None or value_node is None:
        raise TranslationError(
            "Некорректное объявление"
        )
    return name, value_node


def _pop(stack: list):
    """Снимает значение со стека с проверкой."""
    if not stack:
        raise TranslationError(
            "Недостаточно операндов"
        )
    return stack.pop()


def _require_number(value):
    """Проверяет, что значение является числом."""
    if not isinstance(value, Decimal):
        raise TranslationError(
            "Операция требует числа"
        )
    return value


def _apply_binary(op: str, stack: list) -> None:
    """Выполняет бинарную операцию выражения."""
    b = _require_number(_pop(stack))
    a = _require_number(_pop(stack))
    if op == "+":
        stack.append(a + b)
    elif op == "-":
        stack.append(a - b)
    else:
        stack.append(a * b)


def _apply_mod(stack: list) -> None:
    """Выполняет функцию mod."""
    b = _require_number(_pop(stack))
    a = _require_number(_pop(stack))
    if b == ZERO:
        raise TranslationError(
            "Деление по модулю на ноль"
        )
    stack.append(a % b)


def _apply_abs(stack: list) -> None:
    """Выполняет функцию abs."""
    a = _require_number(_pop(stack))
    stack.append(abs(a))


def _apply_name(
    name: str, stack: list, env: dict
) -> None:
    """Обрабатывает имя в постфиксном выражении."""
    if name == "mod":
        _apply_mod(stack)
        return
    if name == "abs":
        _apply_abs(stack)
        return
    if name not in env:
        raise TranslationError(
            f"Неизвестная константа: {name}"
        )
    stack.append(env[name])


def _eval_const_expr(node: Tree, env: dict):
    """Вычисляет постфиксное константное выражение."""
    stack = []
    for token in node.children:
        if not isinstance(token, Token):
            continue
        text = str(token)
        if token.type == "NUMBER":
            stack.append(_parse_number(text))
        elif token.type == "NAME":
            _apply_name(text, stack, env)
        elif text in ("+", "-", "*"):
            _apply_binary(text, stack)
        else:
            raise TranslationError(
                f"Неизвестный токен выражения: {text}"
            )
    if len(stack) != EXPECTED_STACK_SIZE:
        raise TranslationError(
            "Неверное постфиксное выражение"
        )
    return stack[0]


def _eval_value(node: Tree, env: dict):
    """Вычисляет узел значения."""
    if node.data == "number":
        return _parse_number(str(node.children[0]))
    if node.data == "string":
        return _decode_string(str(node.children[0]))
    if node.data == "array":
        return [
            _eval_value(child, env)
            for child in node.children
            if isinstance(child, Tree)
        ]
    if node.data == "dictionary":
        result = {}
        for child in node.children:
            if (
                isinstance(child, Tree)
                and child.data == "entry"
            ):
                name, value_node = _name_and_value(child)
                result[name] = _eval_value(
                    value_node, env
                )
        return result
    if node.data == "const_expr":
        return _eval_const_expr(node, env)
    raise TranslationError(
        f"Неизвестный узел значения: {node.data}"
    )


def _value_to_xml(value):
    """Преобразует значение в XML-элемент."""
    if isinstance(value, Decimal):
        elem = ET.Element("number")
        elem.text = format(value, "f")
        return elem
    if isinstance(value, str):
        elem = ET.Element("string")
        elem.text = value
        return elem
    if isinstance(value, list):
        elem = ET.Element("array")
        for item in value:
            elem.append(_value_to_xml(item))
        return elem
    if isinstance(value, dict):
        elem = ET.Element("dict")
        for key, item in value.items():
            entry = ET.SubElement(
                elem, "entry", key=key
            )
            entry.append(_value_to_xml(item))
        return elem
    raise TranslationError(
        f"Неподдерживаемый тип: {type(value)}"
    )


def translate(text: str) -> ET.Element:
    """Транслирует текст конфигурации в XML."""
    try:
        tree = PARSER.parse(text)
    except LarkError as exc:
        raise TranslationError(
            f"Синтаксическая ошибка: {exc}"
        ) from exc

    env = {}
    root = ET.Element("configuration")

    for node in tree.children:
        if not isinstance(node, Tree):
            continue
        if node.data == "declaration":
            name, value_node = _name_and_value(node)
            value = _eval_value(value_node, env)
            env[name] = value
            const = ET.SubElement(
                root, "const", name=name
            )
            const.append(_value_to_xml(value))
        else:
            value = _eval_value(node, env)
            root.append(_value_to_xml(value))

    return root


def main(argv=None) -> int:
    """Точка входа CLI-инструмента."""
    parser = argparse.ArgumentParser(
        description="Транслятор конфигурации в XML"
    )
    parser.add_argument(
        "-i", "--input", required=True,
        help="Путь к входному файлу"
    )
    parser.add_argument(
        "-o", "--output", required=True,
        help="Путь к выходному XML"
    )
    args = parser.parse_args(argv)

    try:
        with open(
            args.input, "r", encoding="utf-8"
        ) as f:
            text = f.read()
        root = translate(text)
        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")
        tree.write(
            args.output,
            encoding="utf-8",
            xml_declaration=True
        )
    except (OSError, TranslationError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    print(f"XML сохранён: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())