from typing import Dict, List

try:
    from radon.complexity import cc_rank, cc_visit
except Exception:  # Keeps the app importable even before requirements are installed.
    cc_rank = None
    cc_visit = None


class ComplexityService:
    def analyze_python_complexity(self, file_item: Dict) -> List[Dict]:
        if file_item["extension"] != ".py":
            return []

        relative_path = file_item["relative_path"]

        if cc_visit is None or cc_rank is None:
            return [{
                "file": relative_path,
                "name": None,
                "type": "warning",
                "line": None,
                "end_line": None,
                "complexity": None,
                "rank": None,
                "error": "radon is not installed. Run: pip install -r requirements.txt",
            }]

        try:
            blocks = cc_visit(file_item["content"])
        except Exception as ex:
            return [{
                "file": relative_path,
                "name": None,
                "type": "error",
                "line": None,
                "end_line": None,
                "complexity": None,
                "rank": None,
                "error": str(ex),
            }]

        results = []
        for block in blocks:
            results.append({
                "file": relative_path,
                "name": block.name,
                "type": block.__class__.__name__,
                "line": block.lineno,
                "end_line": getattr(block, "endline", None),
                "complexity": block.complexity,
                "rank": cc_rank(block.complexity),
            })
        return results
