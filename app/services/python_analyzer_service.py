import ast
from typing import Dict, List


class PythonSymbolVisitor(ast.NodeVisitor):
    def __init__(self, file_path: str):
        self.file_path = file_path
        self.symbols: List[Dict] = []
        self.imports: List[Dict] = []
        self.calls: List[Dict] = []
        self.current_scope: List[str] = []

    def visit_Import(self, node: ast.Import):
        for alias in node.names:
            self.imports.append({
                "file": self.file_path,
                "module": alias.name,
                "name": alias.asname or alias.name,
                "type": "import",
                "line": node.lineno,
            })
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom):
        module = node.module or ""
        for alias in node.names:
            self.imports.append({
                "file": self.file_path,
                "module": module,
                "name": alias.asname or alias.name,
                "original_name": alias.name,
                "type": "from_import",
                "line": node.lineno,
            })
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef):
        class_name = node.name
        symbol = {
            "file": self.file_path,
            "name": class_name,
            "qualified_name": ".".join(self.current_scope + [class_name]),
            "type": "class",
            "start_line": node.lineno,
            "end_line": getattr(node, "end_lineno", node.lineno),
            "args": [],
            "parent_scope": ".".join(self.current_scope) if self.current_scope else None,
        }
        self.symbols.append(symbol)

        self.current_scope.append(class_name)
        self.generic_visit(node)
        self.current_scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef):
        self._handle_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
        self._handle_function(node, is_async=True)

    def _handle_function(self, node, is_async: bool = False):
        function_name = node.name
        qualified_name = ".".join(self.current_scope + [function_name])

        args = [arg.arg for arg in node.args.args]

        symbol = {
            "file": self.file_path,
            "name": function_name,
            "qualified_name": qualified_name,
            "type": "async_function" if is_async else "function",
            "start_line": node.lineno,
            "end_line": getattr(node, "end_lineno", node.lineno),
            "args": args,
            "parent_scope": ".".join(self.current_scope) if self.current_scope else None,
        }
        self.symbols.append(symbol)

        self.current_scope.append(function_name)
        self.generic_visit(node)
        self.current_scope.pop()

    def visit_Call(self, node: ast.Call):
        call_name = self._get_call_name(node.func)
        if call_name:
            self.calls.append({
                "file": self.file_path,
                "caller_scope": ".".join(self.current_scope) if self.current_scope else None,
                "call_name": call_name,
                "line": node.lineno,
            })
        self.generic_visit(node)

    def _get_call_name(self, node):
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = self._get_call_name(node.value)
            if base:
                return f"{base}.{node.attr}"
            return node.attr
        return None


class PythonAnalyzerService:
    def analyze(self, file_item: Dict) -> Dict:
        content = file_item["content"]
        relative_path = file_item["relative_path"]

        try:
            tree = ast.parse(content)
        except SyntaxError as ex:
            return {
                "file": relative_path,
                "language": "Python",
                "symbols": [],
                "imports": [],
                "calls": [],
                "errors": [{"type": "SyntaxError", "message": str(ex)}],
            }

        visitor = PythonSymbolVisitor(relative_path)
        visitor.visit(tree)

        return {
            "file": relative_path,
            "language": "Python",
            "symbols": visitor.symbols,
            "imports": visitor.imports,
            "calls": visitor.calls,
            "errors": [],
        }
