"""Тесты транслятора Варианта 13."""

import unittest
import xml.etree.ElementTree as ET

from src.translator import translate, TranslationError


def xml_text(text: str) -> str:
    """Возвращает XML-строку для входного текста."""
    root = translate(text)
    return ET.tostring(root, encoding="unicode")


class TestTranslator(unittest.TestCase):
    """Проверка всех конструкций языка."""

    def test_comments_numbers_strings(self) -> None:
        """Комментарии, числа и строки."""
        text = '|# комментарий #|\na: 1\nb: "строка"'
        xml = xml_text(text)
        self.assertIn('name="a"', xml)
        self.assertIn("<number>1</number>", xml)
        self.assertIn("<string>строка</string>", xml)

    def test_nested_arrays_dicts(self) -> None:
        """Вложенные массивы и словари."""
        text = 'a: << 1, @{ x = "y"; } >>'
        xml = xml_text(text)
        self.assertIn("<array>", xml)
        self.assertIn('key="x"', xml)

    def test_postfix_arithmetic(self) -> None:
        """Постфиксные операции +, -, *."""
        text = 'a: 10\nb: !(a 2 + 3 *)'
        xml = xml_text(text)
        self.assertIn("<number>36</number>", xml)

    def test_mod_abs(self) -> None:
        """Функции mod и abs."""
        text = 'a: !(10 3 mod)\nb: !( -5 abs)'
        xml = xml_text(text)
        self.assertIn("<number>1</number>", xml)
        self.assertIn("<number>5</number>", xml)

    def test_unknown_constant(self) -> None:
        """Неизвестная константа — ошибка."""
        with self.assertRaises(TranslationError):
            translate("a: !(b 1 +)")

    def test_syntax_error(self) -> None:
        """Синтаксическая ошибка — сообщение."""
        with self.assertRaises(TranslationError):
            translate("a: @{ x = 1 }")


if __name__ == "__main__":
    unittest.main()