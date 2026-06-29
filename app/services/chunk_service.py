from typing import Dict, List


class ChunkService:
    """Build RAG chunks from the full source code, not only detected symbols.

    The old version created chunks mainly from functions/classes. That misses code in
    frameworks, configs, route files, JSX templates, CSS, SQL, and files where regex
    extraction cannot detect symbols. This version chunks every supported text file by
    line windows, so the RAG index covers the whole readable codebase.
    """

    def build_chunks(self, files: List[Dict], analysis_results: List[Dict]) -> List[Dict]:
        chunks: List[Dict] = []
        analysis_by_file = {result["file"]: result for result in analysis_results}
        chunk_index = 1

        for file_item in files:
            file_path = file_item["relative_path"]
            content = file_item.get("content") or ""
            if not content.strip():
                continue

            result = analysis_by_file.get(file_path, {})
            symbols = result.get("symbols") or []
            imports = result.get("imports") or []
            calls = result.get("calls") or []

            file_chunks = self._chunk_full_file(
                file_item=file_item,
                symbols=symbols,
                imports=imports,
                calls=calls,
                start_chunk_index=chunk_index,
            )
            chunks.extend(file_chunks)
            chunk_index += len(file_chunks)

        return chunks

    def _chunk_full_file(
        self,
        file_item: Dict,
        symbols: List[Dict],
        imports: List[Dict],
        calls: List[Dict],
        start_chunk_index: int,
        window_lines: int = 90,
        overlap_lines: int = 15,
    ) -> List[Dict]:
        file_path = file_item["relative_path"]
        language = file_item.get("language")
        content = file_item.get("content") or ""
        lines = content.splitlines()

        if not lines:
            return []

        chunks = []
        step = max(1, window_lines - overlap_lines)
        chunk_index = start_chunk_index

        for start_idx in range(0, len(lines), step):
            end_idx = min(start_idx + window_lines, len(lines))
            chunk_lines = lines[start_idx:end_idx]
            chunk_content = "\n".join(chunk_lines).strip()

            if not chunk_content:
                continue

            start_line = start_idx + 1
            end_line = end_idx
            covered_symbols = self._symbols_in_range(symbols, start_line, end_line)
            covered_calls = self._calls_in_range(calls, start_line, end_line)
            covered_imports = self._imports_in_range(imports, start_line, end_line)

            primary_symbol = covered_symbols[0] if covered_symbols else None

            chunks.append({
                "chunk_id": f"chunk_{chunk_index:05d}",
                "chunk_kind": "file_window",
                "file": file_path,
                "language": language,
                "symbol_name": primary_symbol.get("name") if primary_symbol else None,
                "symbol_type": primary_symbol.get("type") if primary_symbol else None,
                "qualified_name": primary_symbol.get("qualified_name") if primary_symbol else None,
                "start_line": start_line,
                "end_line": end_line,
                "covered_symbols": [
                    {
                        "name": symbol.get("name"),
                        "qualified_name": symbol.get("qualified_name"),
                        "type": symbol.get("type"),
                        "start_line": symbol.get("start_line"),
                        "end_line": symbol.get("end_line"),
                    }
                    for symbol in covered_symbols[:12]
                ],
                "imports": [
                    {
                        "module": item.get("module"),
                        "name": item.get("name"),
                        "line": item.get("line"),
                    }
                    for item in covered_imports[:12]
                ],
                "calls": [
                    {
                        "call_name": item.get("call_name"),
                        "caller_scope": item.get("caller_scope"),
                        "line": item.get("line"),
                    }
                    for item in covered_calls[:20]
                ],
                "content": chunk_content,
            })
            chunk_index += 1

            if end_idx >= len(lines):
                break

        return chunks

    def _symbols_in_range(self, symbols: List[Dict], start_line: int, end_line: int) -> List[Dict]:
        result = []
        for symbol in symbols:
            symbol_start = symbol.get("start_line") or 0
            symbol_end = symbol.get("end_line") or symbol_start
            if symbol_start <= end_line and symbol_end >= start_line:
                result.append(symbol)
        return result

    def _imports_in_range(self, imports: List[Dict], start_line: int, end_line: int) -> List[Dict]:
        return [item for item in imports if start_line <= (item.get("line") or 0) <= end_line]

    def _calls_in_range(self, calls: List[Dict], start_line: int, end_line: int) -> List[Dict]:
        return [item for item in calls if start_line <= (item.get("line") or 0) <= end_line]
