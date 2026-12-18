"""极简 Lua 表/表达式解析与序列化，用于 worldgenoverride.lua、modoverrides.lua、modinfo.lua。

支持：
- return { ... } 包裹、标识符键 / ["字符串"] 键 / [123] 键、嵌套表、尾逗号
- 字符串（单双引号与转义）、数字、布尔、nil
- 行/块注释、"KLEI     1" 版本头
- 字符串拼接 ..（含跨行）
- 表达式运算：or / and / not / == ~= < > <= >= 与括号（用于 modinfo 中
  `L and "English" or "中文"` 这类多语言写法），配合 symbols 符号表求值
- symbols 中未定义的标识符按"未知 token"处理：表达式在其处截断，atom 位置则报错

不支持（遇到会报错或截断）：函数调用、算术运算、表构造器内的语句。
"""
import re


class LuaParseError(Exception):
    pass


_TOKEN_RE = re.compile(r"""
      (?P<ws>\s+)
    | (?P<comment>--(?:\[(?P<ceq>=*)\[.*?\](?P=ceq)\]|[^\n]*))
    | (?P<longstring>\[(?P<leq>=*)\[.*?\](?P=leq)\])
    | (?P<string>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
    | (?P<op2>~=|==|<=|>=)
    | (?P<number>-?\d+\.?\d*(?:[eE][+-]?\d+)?)
    | (?P<concat>\.\.)
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<punct>[{}\[\]=,;()<>])
""", re.VERBOSE | re.DOTALL)

_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'",
            "a": "\a", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def _unescape(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt == "x" and i + 3 < len(s):
                out.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
                continue
            if nxt.isdigit():
                j = i + 1
                num = ""
                while j < len(s) and s[j].isdigit() and len(num) < 3:
                    num += s[j]
                    j += 1
                out.append(chr(int(num)))
                i = j
                continue
            out.append(_ESCAPES.get(nxt, nxt))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def _truthy(v) -> bool:
    """Lua 真值：只有 false 和 nil 为假（0 和 "" 为真）。"""
    return v is not False and v is not None


def _compare(op: str, left, right):
    if op == "==":
        return left == right
    if op == "~=":
        return left != right
    try:
        if op == "<":
            return left < right
        if op == ">":
            return left > right
        if op == "<=":
            return left <= right
        if op == ">=":
            return left >= right
    except TypeError:
        raise LuaParseError(f"无法比较: {left!r} {op} {right!r}")
    raise LuaParseError(f"未知运算符: {op}")


class _Parser:
    """惰性逐 token 解析：遇到无法识别的字符产出 unknown token（表达式自然截断）。"""

    def __init__(self, text: str, symbols: dict = None, pos: int = 0):
        self.text = text
        self.pos = pos
        self.symbols = symbols or {}
        self._peeked = None

    def _tokenize_next(self):
        while self.pos < len(self.text):
            m = _TOKEN_RE.match(self.text, self.pos)
            if not m:
                ch = self.text[self.pos]
                self.pos += 1
                return ("unknown", ch)
            self.pos = m.end()
            kind = m.lastgroup
            if kind in ("ws", "comment"):
                continue
            return (kind, m.group())
        return (None, None)

    def peek(self):
        if self._peeked is None:
            self._peeked = self._tokenize_next()
        return self._peeked

    def next(self):
        tok = self.peek()
        self._peeked = None
        return tok

    def expect(self, value):
        kind, val = self.next()
        if val != value:
            raise LuaParseError(f"期望 {value!r}，得到 {val!r} (位置 {self.pos})")

    def _is_name(self, word: str) -> bool:
        kind, val = self.peek()
        return kind == "name" and val == word

    # ---- 表达式层级: or < and < not < 比较 < 拼接 < atom ----

    def parse_value(self):
        return self._parse_or()

    def _parse_or(self):
        left = self._parse_and()
        while self._is_name("or"):
            self.next()
            right = self._parse_and()
            left = left if _truthy(left) else right
        return left

    def _parse_and(self):
        left = self._parse_not()
        while self._is_name("and"):
            self.next()
            right = self._parse_not()
            left = right if _truthy(left) else left
        return left

    def _parse_not(self):
        if self._is_name("not"):
            self.next()
            return not _truthy(self._parse_not())
        return self._parse_cmp()

    def _parse_cmp(self):
        left = self._parse_concat()
        kind, val = self.peek()
        if kind == "op2" or val in ("<", ">"):
            self.next()
            right = self._parse_concat()
            left = _compare(val, left, right)
        return left

    def _parse_concat(self):
        left = self._parse_atom()
        while self.peek()[0] == "concat":
            self.next()
            rhs = self._parse_atom()
            if isinstance(left, (dict, list)) or isinstance(rhs, (dict, list)):
                raise LuaParseError("不支持对表进行 .. 拼接")
            left = self._to_lua_string(left) + self._to_lua_string(rhs)
        return left

    @staticmethod
    def _to_lua_string(v) -> str:
        if v is True:
            return "true"
        if v is False:
            return "false"
        if v is None:
            return "nil"
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)

    def _parse_atom(self):
        kind, val = self.peek()
        if val == "{":
            return self.parse_table()
        if val == "(":
            self.next()
            v = self._parse_or()
            self.expect(")")
            return v
        if kind == "longstring":
            self.next()
            # [[...]] / [=[...]=]：去掉外层括号与首个换行
            body = re.sub(r"^\[(=*)\[", "", val)
            body = re.sub(r"\](=*)\]$", "", body)
            if body.startswith("\r\n"):
                body = body[2:]
            elif body.startswith("\n"):
                body = body[1:]
            return body
        if kind == "string":
            self.next()
            return _unescape(val[1:-1])
        if kind == "number":
            self.next()
            return float(val) if ("." in val or "e" in val or "E" in val) else int(val)
        if kind == "name":
            self.next()
            if val == "true":
                return True
            if val == "false":
                return False
            if val == "nil":
                return None
            if val in self.symbols:
                return self.symbols[val]
            raise LuaParseError(f"不支持的标识符值: {val!r}（可能引用了变量）")
        raise LuaParseError(f"意外的 token: {val!r}")

    def _recover_in_table(self):
        """表项解析失败后恢复：跳到下一项（深度 0 的 ,）或表尾（}）。"""
        depth = 0
        while True:
            kind, val = self.next()
            if kind is None:
                raise LuaParseError("表未闭合（恢复失败）")
            if val in ("{", "[", "("):
                depth += 1
            elif val in ("]", ")"):
                depth -= 1
            elif val == "}":
                if depth == 0:
                    self._peeked = ("punct", "}")  # 退回表尾括号
                    return
                depth -= 1
            elif val == "," and depth == 0:
                return

    def parse_table(self):
        self.expect("{")
        result = {}
        array_items = []
        while True:
            kind, val = self.peek()
            if val == "}":
                self.next()
                break
            if val == ";":
                self.next()
                continue
            try:
                if kind == "name" and val not in ("and", "or", "not"):
                    # 需要区分 标识符键= 与 表达式值：向前看一个 token
                    save = (self.pos, self._peeked)
                    self.next()
                    if self.peek()[1] == "=":
                        self.next()
                        result[val] = self.parse_value()
                    else:
                        self.pos, self._peeked = save
                        array_items.append(self.parse_value())
                elif val == "[":
                    self.next()
                    k = self.parse_value()
                    self.expect("]")
                    self.expect("=")
                    result[k] = self.parse_value()
                else:
                    array_items.append(self.parse_value())
            except LuaParseError:
                # 跳过无法解析的表项（函数调用、未定义变量等），如 modinfo 里的
                # SkipSpace("...") 装饰项；对配置提取来说丢弃比整体失败好
                self._recover_in_table()
                continue
            kind, val = self.peek()
            if val == ",":
                self.next()
            elif val == "}":
                continue
            else:
                raise LuaParseError(f"表中期望 , 或 }}，得到 {val!r}")
        if array_items and not result:
            return array_items
        if array_items:
            for idx, item in enumerate(array_items, 1):
                result[idx] = item
        return result


def loads(text: str, symbols: dict = None):
    """解析 Lua 文件内容为 Python 对象（dict/list/标量）。

    自动剥离 Klei 存档文件的 "KLEI     1" 版本头。
    symbols: 可选变量符号表（如 {"locale": "zh"}），用于解析引用变量的表达式。
    """
    text = re.sub(r"^\s*KLEI\s+\d+\s*", "", text)
    p = _Parser(text, symbols)
    if p.peek()[1] == "return":
        p.next()
    return p.parse_value()


def parse_expression(text: str, pos: int = 0, symbols: dict = None):
    """从 pos 处解析一个表达式（前缀），忽略其后内容。用于 `key = <表达式>` 取值。"""
    p = _Parser(text, symbols, pos)
    return p.parse_value()


def _is_identifier(s: str) -> bool:
    return re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", s) is not None and s not in (
        "true", "false", "nil", "end", "function", "local", "return", "and", "or", "not")


def _dump_value(value, indent: int) -> str:
    pad = "    " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines = ["{"]
        for k, v in value.items():
            if isinstance(k, str) and _is_identifier(k):
                key = k
            elif isinstance(k, str):
                key = f'["{_escape(k)}"]'
            else:
                key = f"[{k}]"
            lines.append(f"{pad}    {key} = {_dump_value(v, indent + 1)},")
        lines.append(pad + "}")
        return "\n".join(lines)
    if isinstance(value, (list, tuple)):
        if not value:
            return "{}"
        inner = ", ".join(_dump_value(v, 0) for v in value)
        return "{ " + inner + " }"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "nil"
    if isinstance(value, str):
        return f'"{_escape(value)}"'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def dumps(value, header: str = "") -> str:
    body = _dump_value(value, 0)
    if header:
        return f"{header}\n\nreturn {body}\n"
    return f"return {body}\n"
