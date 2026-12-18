"""cluster.ini / server.ini 读写（INI 格式，无 section 嵌套）。"""
import os


def loads(text: str) -> dict:
    result = {}
    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            result.setdefault(section, {})
        elif "=" in line and section is not None:
            key, value = line.split("=", 1)
            result[section][key.strip()] = value.strip()
    return result


def read_ini(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return loads(f.read())


def dumps(data: dict) -> str:
    lines = []
    for section, kv in data.items():
        lines.append(f"[{section}]")
        for key, value in kv.items():
            lines.append(f"{key} = {value}")
        lines.append("")
    return "\n".join(lines)


def write_ini(path: str, data: dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(dumps(data))
