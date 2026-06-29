import re
from typing import Dict, List


class GenericAnalyzerService:
    IMPORT_PATTERNS = [
        re.compile(r"^\s*import\s+.*?from\s+['\"](.+?)['\"]", re.MULTILINE),
        re.compile(r"^\s*import\s+['\"](.+?)['\"]", re.MULTILINE),
        re.compile(r"^\s*const\s+.*?=\s*require\(['\"](.+?)['\"]\)", re.MULTILINE),
        re.compile(r"^\s*using\s+([\w\.]+)\s*;", re.MULTILINE),
        re.compile(r"^\s*import\s+([\w\.]+)\s*;", re.MULTILINE),
        re.compile(r"^\s*#include\s+[<\"](.+?)[>\"]", re.MULTILINE),
    ]

    CLASS_PATTERNS = [
        re.compile(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)"),
        re.compile(r"\binterface\s+([A-Za-z_][A-Za-z0-9_]*)"),
    ]

    FUNCTION_PATTERNS = [
        re.compile(r"\bfunction\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
        re.compile(r"\b(public|private|protected|static|async|final|override|virtual|internal|external|\s)+\s*[\w\<\>\[\]\?]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
        re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\([^)]*\)\s*=>"),
        re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*\([^)]*\)\s*=>"),
    ]

    CALL_PATTERN = re.compile(r"\b([A-Za-z_][A-Za-z0-9_\.]*)\s*\(")
    IGNORED_CALLS = {"if", "for", "while", "switch", "catch", "return", "function", "class", "console.log"}

    def analyze(self, file_item: Dict) -> Dict:
        content = file_item["content"]
        relative_path = file_item["relative_path"]
        language = file_item["language"]

        return {
            "file": relative_path,
            "language": language,
            "symbols": self._extract_symbols(relative_path, content),
            "imports": self._extract_imports(relative_path, content),
            "calls": self._extract_calls(relative_path, content),
            "errors": [],
        }

    def _line_number_from_index(self, content: str, index: int) -> int:
        return content[:index].count("\n") + 1

    def _extract_imports(self, file_path: str, content: str) -> List[Dict]:
        imports = []
        for pattern in self.IMPORT_PATTERNS:
            for match in pattern.finditer(content):
                imports.append({
                    "file": file_path,
                    "module": match.group(1),
                    "name": match.group(1),
                    "type": "import",
                    "line": self._line_number_from_index(content, match.start()),
                })
        return imports

    def _extract_symbols(self, file_path: str, content: str) -> List[Dict]:
        symbols = []

        for pattern in self.CLASS_PATTERNS:
            for match in pattern.finditer(content):
                name = match.group(1)
                start_line = self._line_number_from_index(content, match.start())
                symbols.append({
                    "file": file_path,
                    "name": name,
                    "qualified_name": name,
                    "type": "class",
                    "start_line": start_line,
                    "end_line": start_line,
                    "args": [],
                    "parent_scope": None,
                })

        for pattern in self.FUNCTION_PATTERNS:
            for match in pattern.finditer(content):
                name = match.group(2) if len(match.groups()) >= 2 and match.group(2) else match.group(1)
                if name in {"public", "private", "protected", "static", "async", "final"}:
                    continue
                start_line = self._line_number_from_index(content, match.start())
                symbols.append({
                    "file": file_path,
                    "name": name,
                    "qualified_name": name,
                    "type": "function",
                    "start_line": start_line,
                    "end_line": start_line,
                    "args": [],
                    "parent_scope": None,
                })

        symbols.sort(key=lambda item: (item["start_line"], item["name"]))
        return symbols

    def _extract_calls(self, file_path: str, content: str) -> List[Dict]:
        calls = []
        for match in self.CALL_PATTERN.finditer(content):
            call_name = match.group(1)
            if call_name in self.IGNORED_CALLS:
                continue
            calls.append({
                "file": file_path,
                "caller_scope": None,
                "call_name": call_name,
                "line": self._line_number_from_index(content, match.start()),
            })
        return calls
