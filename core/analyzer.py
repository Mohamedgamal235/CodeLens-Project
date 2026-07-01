import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Any, Tuple


ENTRY_POINT_NAMES = {
    "app.py",
    "main.py",
    "manage.py",
    "server.py",
    "Program.cs",
    "Startup.cs",
    "index.js",
    "index.ts",
    "main.js",
    "main.ts",
    "main.tsx",
    "app.js",
    "app.ts",
    "App.tsx",
    "package.json",
    "docker-compose.yml",
    "Dockerfile",
}

DEPENDENCY_FILE_NAMES = {
    "requirements.txt",
    "pyproject.toml",
    "Pipfile",
    "package.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    ".csproj",
    "composer.json",
    "go.mod",
    "Cargo.toml",
    "pubspec.yaml",
}


def _line_number(content: str, index: int) -> int:
    return content[:index].count("\n") + 1


def _add_symbol(
    symbols: List[Dict[str, Any]],
    name: str,
    symbol_type: str,
    file_path: str,
    line: int,
    language: str,
) -> None:
    if not name:
        return

    if name in {"if", "for", "while", "switch", "catch", "return"}:
        return

    symbols.append(
        {
            "name": name,
            "type": symbol_type,
            "file": file_path,
            "line": line,
            "language": language,
        }
    )


def _extract_python(content: str, file_path: str, language: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    symbols = []
    imports = []

    patterns = [
        (r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)", "class"),
        (r"^\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)", "function"),
    ]

    for pattern, symbol_type in patterns:
        for match in re.finditer(pattern, content, flags=re.MULTILINE):
            _add_symbol(symbols, match.group(1), symbol_type, file_path, _line_number(content, match.start()), language)

    for match in re.finditer(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", content, flags=re.MULTILINE):
        module = match.group(1) or match.group(2)
        imports.append({"file": file_path, "module": module, "line": _line_number(content, match.start())})

    return symbols, imports


def _extract_csharp(content: str, file_path: str, language: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    symbols = []
    imports = []

    for match in re.finditer(r"\b(class|interface|record|enum)\s+([A-Za-z_][A-Za-z0-9_]*)", content):
        _add_symbol(symbols, match.group(2), match.group(1), file_path, _line_number(content, match.start()), language)

    method_pattern = re.compile(
        r"^\s*(?:public|private|protected|internal)?\s*"
        r"(?:static\s+)?(?:async\s+)?"
        r"[\w<>\[\],.?]+\s+"
        r"([A-Za-z_][A-Za-z0-9_]*)\s*"
        r"\([^;{}]*\)\s*(?:\{|=>)",
        flags=re.MULTILINE,
    )

    for match in method_pattern.finditer(content):
        _add_symbol(symbols, match.group(1), "method", file_path, _line_number(content, match.start()), language)

    for match in re.finditer(r"^\s*using\s+([\w.]+)\s*;", content, flags=re.MULTILINE):
        imports.append({"file": file_path, "module": match.group(1), "line": _line_number(content, match.start())})

    return symbols, imports


def _extract_js_ts(content: str, file_path: str, language: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    symbols = []
    imports = []

    patterns = [
        (r"\bclass\s+([A-Za-z_$][A-Za-z0-9_$]*)", "class"),
        (r"\bfunction\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(", "function"),
        (r"\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>", "function"),
        (r"\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?function", "function"),
        (r"\bexport\s+default\s+function\s+([A-Za-z_$][A-Za-z0-9_$]*)", "function"),
    ]

    for pattern, symbol_type in patterns:
        for match in re.finditer(pattern, content):
            _add_symbol(symbols, match.group(1), symbol_type, file_path, _line_number(content, match.start()), language)

    import_patterns = [
        r"^\s*import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]",
        r"^\s*import\s+['\"]([^'\"]+)['\"]",
        r"require\(['\"]([^'\"]+)['\"]\)",
    ]

    for pattern in import_patterns:
        for match in re.finditer(pattern, content, flags=re.MULTILINE):
            imports.append({"file": file_path, "module": match.group(1), "line": _line_number(content, match.start())})

    return symbols, imports


def _extract_java_like(content: str, file_path: str, language: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    symbols = []
    imports = []

    for match in re.finditer(r"\b(class|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)", content):
        _add_symbol(symbols, match.group(2), match.group(1), file_path, _line_number(content, match.start()), language)

    method_pattern = re.compile(
        r"^\s*(?:public|private|protected)?\s*"
        r"(?:static\s+)?"
        r"[\w<>\[\],.?]+\s+"
        r"([A-Za-z_][A-Za-z0-9_]*)\s*"
        r"\([^;{}]*\)\s*\{",
        flags=re.MULTILINE,
    )

    for match in method_pattern.finditer(content):
        _add_symbol(symbols, match.group(1), "method", file_path, _line_number(content, match.start()), language)

    for match in re.finditer(r"^\s*import\s+([\w.*]+)\s*;", content, flags=re.MULTILINE):
        imports.append({"file": file_path, "module": match.group(1), "line": _line_number(content, match.start())})

    return symbols, imports


def _extract_generic(content: str, file_path: str, language: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    symbols = []
    imports = []

    generic_patterns = [
        (r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", "class"),
        (r"\bfunction\s+([A-Za-z_][A-Za-z0-9_]*)", "function"),
        (r"\bdef\s+([A-Za-z_][A-Za-z0-9_]*)", "function"),
    ]

    for pattern, symbol_type in generic_patterns:
        for match in re.finditer(pattern, content):
            _add_symbol(symbols, match.group(1), symbol_type, file_path, _line_number(content, match.start()), language)

    return symbols, imports


def extract_symbols_and_imports(file_info: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    content = file_info.get("content", "")
    file_path = file_info["path"]
    language = file_info["language"]

    if not content:
        return [], []

    if language == "Python":
        return _extract_python(content, file_path, language)

    if language == "C#":
        return _extract_csharp(content, file_path, language)

    if language in {"JavaScript", "TypeScript", "React JSX", "React TSX"}:
        return _extract_js_ts(content, file_path, language)

    if language in {"Java", "Kotlin", "C++", "C", "Go"}:
        return _extract_java_like(content, file_path, language)

    return _extract_generic(content, file_path, language)


def detect_entry_points(files: List[Dict[str, Any]]) -> List[str]:
    result = []

    for file in files:
        path = file["path"]
        name = Path(path).name

        if name in ENTRY_POINT_NAMES:
            result.append(path)

    return result[:25]


def detect_dependency_files(files: List[Dict[str, Any]]) -> List[str]:
    result = []

    for file in files:
        path = file["path"]
        name = Path(path).name

        if name in DEPENDENCY_FILE_NAMES or name.endswith(".csproj"):
            result.append(path)

    return result[:25]


def detect_main_modules(files: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    counter = Counter()

    for file in files:
        parts = Path(file["path"]).parts
        if len(parts) > 1:
            counter[parts[0]] += 1
        else:
            counter["root"] += 1

    return [{"module": name, "files": count} for name, count in counter.most_common(12)]


def analyze_files(files: List[Dict[str, Any]]) -> Dict[str, Any]:
    all_symbols: List[Dict[str, Any]] = []
    all_imports: List[Dict[str, Any]] = []

    language_counter = Counter()
    extension_counter = Counter()

    for file in files:
        language_counter[file["language"]] += 1
        extension_counter[file["extension"] or "[no extension]"] += 1

        symbols, imports = extract_symbols_and_imports(file)
        all_symbols.extend(symbols)
        all_imports.extend(imports)

    symbols_by_type = Counter(symbol["type"] for symbol in all_symbols)

    return {
        "total_files": len(files),
        "readable_files": sum(1 for file in files if file.get("was_read")),
        "total_lines": sum(file.get("line_count", 0) for file in files),
        "languages": dict(language_counter.most_common()),
        "extensions": dict(extension_counter.most_common()),
        "symbols": all_symbols,
        "imports": all_imports,
        "symbols_by_type": dict(symbols_by_type.most_common()),
        "entry_points": detect_entry_points(files),
        "dependency_files": detect_dependency_files(files),
        "main_modules": detect_main_modules(files),
    }
