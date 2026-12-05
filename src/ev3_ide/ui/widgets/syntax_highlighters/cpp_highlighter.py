from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat


class CppHighlighter(QSyntaxHighlighter):

    NORMAL = 0
    MULTILINE_COMMENT = 1

    def __init__(self, document):
        super().__init__(document)

        self.formats = {
            "keyword": self.create_format("#cf8e6d"),
            "type": self.create_format("#cf8e6d"),
            "preprocessor": self.create_format("#b3ae60"),
            "include_header": self.create_format("#6aab73"),
            "string": self.create_format("#6aab73"),
            "comment": self.create_format("#7a7e85"),
            "number": self.create_format("#2aacb8"),
            "operator": self.create_format("#d4d4d4"),
            "function": self.create_format("#54bafd"),
            "namespace_or_class": self.create_format("#c77dbb"),
        }

        cpp_keywords = [
            "alignas",
            "alignof",
            "and",
            "and_eq",
            "asm",
            "auto",
            "bitand",
            "bitor",
            "break",
            "case",
            "catch",
            "class",
            "compl",
            "concept",
            "const",
            "consteval",
            "constexpr",
            "constinit",
            "const_cast",
            "continue",
            "co_await",
            "co_return",
            "co_yield",
            "decltype",
            "default",
            "delete",
            "do",
            "dynamic_cast",
            "else",
            "enum",
            "explicit",
            "export",
            "extern",
            "false",
            "for",
            "friend",
            "goto",
            "if",
            "inline",
            "mutable",
            "namespace",
            "new",
            "noexcept",
            "not",
            "not_eq",
            "nullptr",
            "operator",
            "or",
            "or_eq",
            "private",
            "protected",
            "public",
            "register",
            "reinterpret_cast",
            "requires",
            "return",
            "sizeof",
            "static",
            "static_assert",
            "static_cast",
            "struct",
            "switch",
            "template",
            "this",
            "thread_local",
            "throw",
            "true",
            "try",
            "typedef",
            "typeid",
            "typename",
            "union",
            "using",
            "virtual",
            "volatile",
            "while",
            "xor",
            "xor_eq",
        ]

        cpp_types = [
            "void",
            "bool",
            "char",
            "char8_t",
            "char16_t",
            "char32_t",
            "wchar_t",
            "short",
            "int",
            "long",
            "signed",
            "unsigned",
            "float",
            "double",
            "int8_t",
            "int16_t",
            "int32_t",
            "int64_t",
            "uint8_t",
            "uint16_t",
            "uint32_t",
            "uint64_t",
            "size_t",
            "ptrdiff_t",
            "intptr_t",
            "uintptr_t",
            "string",
            "string_view",
            "vector",
            "array",
            "map",
            "unordered_map",
            "set",
            "unique_ptr",
            "shared_ptr",
            "weak_ptr",
            "optional",
            "variant",
            "span",
            "function",
            "thread",
            "mutex",
            "atomic",
            "lv_obj_t",
            "lv_color_t",
            "lv_event_t",
            "lv_style_t",
            "lv_group_t",
        ]

        keywords = "|".join(QRegularExpression.escape(w) for w in cpp_keywords)
        self.keyword_pattern = self.compile_pattern(rf"\b(?:{keywords})\b")

        types = "|".join(QRegularExpression.escape(w) for w in cpp_types)
        self.type_pattern = self.compile_pattern(rf"\b(?:{types})\b")

        # Präprozessor-Direktiven (#include, #define, #pragma, #if, ...)
        self.preprocessor_pattern = self.compile_pattern(r"^\s*#\s*(?:include|define|undef|if|ifdef|ifndef|else|elif|endif|pragma|error|warning)\b")

        # Header in spitzen Klammern bei #include <...>
        self.include_header_pattern = self.compile_pattern(r"^\s*#\s*include\s*(<[^>]+>)")

        # C++ Zahlen (inkl. Hex, Binär, Oktal, C++14 '-Trennzeichen und Suffixen wie u, ll, f)
        self.number_pattern = self.compile_pattern(
            r"\b(?:"
            r"0[xX][0-9a-fA-F](?:'?[0-9a-fA-F])*|"
            r"0[bB][01](?:'?[01])*|"
            r"0[oO][0-7](?:'?[0-7])*|"
            r"(?:\d(?:'?\d)*(?:\.(?:\d(?:'?\d)*)?)?|\.\d(?:'?\d)*)"
            r"(?:[eE][+-]?\d(?:'?\d)*)?"
            r")(?:[uUlLfF]{0,3})\b"
        )

        # C++ Operatoren (inkl. ::, ->*, <=>, <<=, >>=)
        self.operator_pattern = self.compile_pattern(
            r"<=>|->\*|\.\*|::|<<=|>>=|"
            r"\+\+|--|->|&&|\|\||<<|>>|"
            r"[+\-*/%&|^~<>!=]=?"
        )

        # Namespaces / Klassen vor '::' (z. B. std::, ev3dev::, ev3_gui::)
        self.scope_pattern = self.compile_pattern(r"\b([A-Za-z_]\w*)\s*::")

        # Funktionsdefinitionen und -aufrufe (Bezeichner direkt vor '(')
        self.function_pattern = self.compile_pattern(r"\b([A-Za-z_]\w*)\s*(?=\()")

        # String- und Char-Präfixe (u8"...", L"...", R"(...)", 'a', "...")
        self.string_start_pattern = self.compile_pattern(r'(?:u8|u|U|L)?(?:R"\(|"|' + r"')")

    @staticmethod
    def create_format(color, bold=False):
        text_format = QTextCharFormat()
        text_format.setForeground(QColor(color))
        if bold:
            text_format.setFontWeight(QFont.Weight.Bold)
        return text_format

    @staticmethod
    def compile_pattern(pattern):
        expression = QRegularExpression(pattern)
        if not expression.isValid():
            raise ValueError(f"Ungültiger Regex: {expression.errorString()}")
        return expression

    @staticmethod
    def is_protected(position, protected_ranges):
        return any(start <= position < end for start, end in protected_ranges)

    def highlight_strings_and_comments(self, text):
        protected_ranges = []
        previous_state = self.previousBlockState()

        # Prüfen, ob die vorherige Zeile in einem /* ... */ Kommentar geendet hat
        if previous_state == self.MULTILINE_COMMENT:
            end = text.find("*/")
            if end == -1:
                self.setFormat(0, len(text), self.formats["comment"])
                protected_ranges.append((0, len(text)))
                self.setCurrentBlockState(self.MULTILINE_COMMENT)
                return protected_ranges
            self.setFormat(0, end + 2, self.formats["comment"])
            protected_ranges.append((0, end + 2))
            position = end + 2
        else:
            position = 0
        self.setCurrentBlockState(self.NORMAL)

        while position < len(text):
            if text[position : position + 2] == "//":
                self.setFormat(position, len(text) - position, self.formats["comment"])
                protected_ranges.append((position, len(text)))
                break

            if text[position : position + 2] == "/*":
                end = text.find("*/", position + 2)
                if end == -1:
                    self.setFormat(position, len(text) - position, self.formats["comment"])
                    protected_ranges.append((position, len(text)))
                    self.setCurrentBlockState(self.MULTILINE_COMMENT)
                    break
                end += 2
                self.setFormat(position, end - position, self.formats["comment"])
                protected_ranges.append((position, end))
                position = end
                continue

            match = self.string_start_pattern.match(text, position, QRegularExpression.MatchType.NormalMatch, QRegularExpression.MatchOption.AnchorAtOffsetMatchOption,)
            if not match.hasMatch():
                position += 1
                continue
            start = match.capturedStart()
            delimiter_start = match.capturedEnd()
            prefix_and_delimiter = match.captured()

            if prefix_and_delimiter.endswith('R"('):
                end = text.find(')"', delimiter_start)
                end = len(text) if end == -1 else end + 2
            else:
                quote = text[delimiter_start - 1]
                end = delimiter_start
                while end < len(text):
                    if text[end] == "\\":
                        end += 2
                        continue
                    if text[end] == quote:
                        end += 1
                        break
                    end += 1

            self.setFormat(start, end - start, self.formats["string"])
            protected_ranges.append((start, end))
            position = end

        return protected_ranges

    def apply_pattern(self, text, pattern, text_format, protected_ranges, group=0):
        iterator = pattern.globalMatch(text)
        while iterator.hasNext():
            match = iterator.next()
            start = match.capturedStart(group)
            length = match.capturedLength(group)
            if start < 0 or length <= 0:
                continue
            end = start + length
            if self.is_protected(start, protected_ranges):
                continue
            if any(start < p_end and end > p_start for p_start, p_end in protected_ranges):
                continue
            self.setFormat(start, length, text_format)

    # ---------------------------------------------
    # Haupt-Highlight-Durchlauf pro Zeile
    # ---------------------------------------------
    def highlightBlock(self, text):
        # 1. Strings, Char-Literale und Kommentare (// und /* ... */)
        protected_ranges = self.highlight_strings_and_comments(text)
        # 2. Präprozessor (#include, #define, ...) & <header.h>
        self.apply_pattern(text, self.preprocessor_pattern, self.formats["preprocessor"], protected_ranges,)
        self.apply_pattern(text, self.include_header_pattern, self.formats["include_header"], protected_ranges, group=1,)
        # 3. Namespaces / Klassen vor '::' (z. B. std, ev3dev, ev3_gui)
        self.apply_pattern(text, self.scope_pattern, self.formats["namespace_or_class"], protected_ranges, group=1,)
        # 4. Funktionen & Methoden (vor '(')
        self.apply_pattern(text, self.function_pattern, self.formats["function"], protected_ranges, group=1,)
        # 5. Typen & Keywords (überschreiben ggf. konstruktorähnliche Treffer sauber)
        self.apply_pattern(text, self.type_pattern, self.formats["type"], protected_ranges)
        self.apply_pattern(text, self.keyword_pattern, self.formats["keyword"], protected_ranges)
        # 6. Zahlen & Operatoren
        self.apply_pattern(text, self.number_pattern, self.formats["number"], protected_ranges)
        self.apply_pattern(text, self.operator_pattern, self.formats["operator"], protected_ranges)