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
    bases: List[str] = None,
    signature: str = "",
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
            "bases": bases or [],
            # The full parameter list as written, e.g. "self, input_data,
            # threshold=0.5" — this is what lets slides/chat describe a
            # symbol's actual DECLARATION (its real signature) instead of
            # just its bare name, which is what "details in the
            # declaration" needs.
            "signature": signature,
        }
    )


def _extract_python(content: str, file_path: str, language: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    symbols = []
    imports = []

    class_pattern = re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?\s*:", flags=re.MULTILINE)
    for match in class_pattern.finditer(content):
        name = match.group(1)
        bases_raw = match.group(2) or ""
        bases = [b.strip().split("=")[-1].strip().split(".")[-1] for b in bases_raw.split(",") if b.strip() and b.strip() != "object"]
        _add_symbol(symbols, name, "class", file_path, _line_number(content, match.start()), language, bases=bases)

    for match in re.finditer(r"^\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)", content, flags=re.MULTILINE):
        _add_symbol(
            symbols, match.group(1), "function", file_path, _line_number(content, match.start()), language,
            signature=match.group(2).strip(),
        )

    for match in re.finditer(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", content, flags=re.MULTILINE):
        module = match.group(1) or match.group(2)
        imports.append({"file": file_path, "module": module, "line": _line_number(content, match.start())})

    return symbols, imports


def _extract_csharp(content: str, file_path: str, language: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    symbols = []
    imports = []

    for match in re.finditer(r"\b(class|interface|record|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*([\w\s,<>.]+?))?\s*\{", content):
        bases_raw = match.group(3) or ""
        bases = [b.strip().split("<")[0].split(".")[-1] for b in bases_raw.split(",") if b.strip()]
        _add_symbol(symbols, match.group(2), match.group(1), file_path, _line_number(content, match.start()), language, bases=bases)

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

    for match in re.finditer(r"\bclass\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*(?:extends\s+([A-Za-z_$][A-Za-z0-9_$.]*))?", content):
        bases = [match.group(2).split(".")[-1]] if match.group(2) else []
        _add_symbol(symbols, match.group(1), "class", file_path, _line_number(content, match.start()), language, bases=bases)

    patterns = [
        (r"\bfunction\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)", "function"),
    ]
    for pattern, symbol_type in patterns:
        for match in re.finditer(pattern, content):
            _add_symbol(
                symbols, match.group(1), symbol_type, file_path, _line_number(content, match.start()), language,
                signature=match.group(2).strip(),
            )

    patterns_no_signature = [
        (r"\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>", "function"),
        (r"\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?function", "function"),
        (r"\bexport\s+default\s+function\s+([A-Za-z_$][A-Za-z0-9_$]*)", "function"),
    ]

    for pattern, symbol_type in patterns_no_signature:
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

    for match in re.finditer(
        r"\b(class|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)"
        r"(?:\s+extends\s+([A-Za-z_][A-Za-z0-9_.<>]*))?"
        r"(?:\s+implements\s+([\w\s,.<>]+?))?\s*\{",
        content,
    ):
        bases = []
        if match.group(3):
            bases.append(match.group(3).split("<")[0].split(".")[-1])
        if match.group(4):
            bases.extend(b.strip().split("<")[0].split(".")[-1] for b in match.group(4).split(",") if b.strip())
        _add_symbol(symbols, match.group(2), match.group(1), file_path, _line_number(content, match.start()), language, bases=bases)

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


def parse_dependencies(files: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parses the ACTUAL dependency names/versions out of dependency-manifest
    file contents (requirements.txt, package.json, pyproject.toml, Pipfile,
    go.mod, Cargo.toml, composer.json, pubspec.yaml, .csproj, pom.xml) —
    previously only the manifest file *paths* were detected
    (`detect_dependency_files`), with no visibility into what the project
    actually depends on, which is exactly what's needed to answer "what are
    this project's dependencies" or estimate hardware needs.

    Best-effort/regex-based, not a full package-manager parser — some edge
    cases (e.g. complex Gradle DSL) are intentionally left unparsed rather
    than guessed at.
    """
    dependencies: List[Dict[str, Any]] = []

    def add(name: str, version: str, source: str) -> None:
        name = (name or "").strip()
        if name:
            dependencies.append({"name": name, "version": (version or "").strip(), "source": source})

    for file in files:
        name = Path(file["path"]).name
        content = file.get("content", "")
        if not content:
            continue
        path = file["path"]

        try:
            if name == "requirements.txt":
                for line in content.splitlines():
                    line = line.split("#", 1)[0].strip()
                    if not line or line.startswith("-"):
                        continue
                    m = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*([<>=!~].*)?$", line)
                    if m:
                        add(m.group(1), m.group(2) or "", path)

            elif name == "package.json":
                import json as _json
                data = _json.loads(content)
                for section in ("dependencies", "devDependencies"):
                    for dep_name, version in (data.get(section) or {}).items():
                        add(dep_name, str(version), path)

            elif name == "pyproject.toml":
                dep_block = re.search(r"dependencies\s*=\s*\[(.*?)\]", content, re.DOTALL)
                if dep_block:
                    for item in re.finditer(r'"([^"]+)"', dep_block.group(1)):
                        m = re.match(r"^([A-Za-z0-9_.\-]+)\s*([<>=!~].*)?$", item.group(1).strip())
                        if m:
                            add(m.group(1), m.group(2) or "", path)

            elif name == "Pipfile":
                in_packages = False
                for line in content.splitlines():
                    stripped = line.strip()
                    if stripped.lower().startswith("[packages]"):
                        in_packages = True
                        continue
                    if stripped.startswith("["):
                        in_packages = False
                        continue
                    if in_packages and "=" in stripped:
                        dep_name, _, version = stripped.partition("=")
                        add(dep_name, version.strip().strip('"'), path)

            elif name == "go.mod":
                for m in re.finditer(r"^\s*([\w./\-]+)\s+(v[\w.\-+]+)", content, re.MULTILINE):
                    add(m.group(1), m.group(2), path)

            elif name == "Cargo.toml":
                dep_block = re.search(r"\[dependencies\](.*?)(?:\n\[|\Z)", content, re.DOTALL)
                if dep_block:
                    for m in re.finditer(r'^\s*([\w\-]+)\s*=\s*"([^"]+)"', dep_block.group(1), re.MULTILINE):
                        add(m.group(1), m.group(2), path)

            elif name == "composer.json":
                import json as _json
                data = _json.loads(content)
                for section in ("require", "require-dev"):
                    for dep_name, version in (data.get(section) or {}).items():
                        add(dep_name, str(version), path)

            elif name == "pubspec.yaml":
                in_deps = False
                for line in content.splitlines():
                    if line.strip().startswith("dependencies:"):
                        in_deps = True
                        continue
                    if in_deps:
                        if line and not line[0].isspace():
                            in_deps = False
                            continue
                        m = re.match(r"^\s{2}([\w\-]+):\s*(.*)$", line)
                        if m and m.group(1) not in ("flutter", "sdk"):
                            add(m.group(1), m.group(2), path)

            elif name.endswith(".csproj"):
                for m in re.finditer(r'<PackageReference\s+Include="([^"]+)"\s+Version="([^"]+)"', content):
                    add(m.group(1), m.group(2), path)

            elif name == "pom.xml":
                for m in re.finditer(r"<artifactId>([\w\-.]+)</artifactId>", content):
                    add(m.group(1), "", path)
        except Exception:
            # A malformed manifest shouldn't break the whole analysis —
            # just skip parsing that one file's dependencies.
            continue

    # De-duplicate by (name, source) while preserving order.
    seen = set()
    deduped = []
    for dep in dependencies:
        key = (dep["name"].lower(), dep["source"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(dep)

    return deduped[:300]


# Dependency name -> what it signals about how demanding the project is to
# actually run. Matched case-insensitively against parsed dependency names.
_GPU_HEAVY_DEPS = {
    # Python / PyPI
    "torch", "torchvision", "torchaudio", "tensorflow", "tensorflow-gpu",
    "jax", "jaxlib", "transformers", "keras", "onnxruntime-gpu",
    "detectron2", "mxnet", "paddlepaddle", "bitsandbytes", "accelerate",
    "diffusers", "vllm", "deepspeed", "flash-attn", "xformers",
    # .NET / NuGet
    "microsoft.ml", "microsoft.ml.onnxruntime", "microsoft.ml.onnxruntime.gpu",
    "torchsharp", "tensorflow.net", "scisharp.tensorflow.redist-windows-gpu",
    "managedcuda",
    # npm / JS-TS
    "@tensorflow/tfjs-node-gpu", "@tensorflow/tfjs", "onnxruntime-node",
    "face-api.js", "@xenova/transformers",
    # Java / Maven-Gradle
    "org.tensorflow:tensorflow", "org.deeplearning4j:deeplearning4j-core",
    "ai.djl:api", "org.nd4j:nd4j-cuda",
    # Go
    "gorgonia.org/gorgonia", "gorgonia.org/cu",
}
_DATA_HEAVY_DEPS = {
    # Python / PyPI
    "pyspark", "dask", "ray", "polars", "pandas", "numpy", "scipy",
    "opencv-python", "opencv-python-headless", "scikit-learn", "scikit-image",
    # .NET / NuGet
    "mathnet.numerics", "apache.arrow", "parquet.net", "csvhelper",
    "system.numerics.tensors",
    # npm / JS-TS
    "danfojs-node", "apache-arrow", "sharp", "jimp",
    # Java / Maven-Gradle
    "org.apache.spark:spark-core", "org.apache.commons:commons-math3",
    "org.nd4j:nd4j-native", "org.apache.parquet:parquet-avro",
    # Go
    "gonum.org/v1/gonum",
}
_EXTERNAL_SERVICE_DEPS = {
    # Python / PyPI
    "psycopg2", "psycopg2-binary", "pymysql", "mysqlclient", "redis",
    "pymongo", "sqlalchemy", "cassandra-driver", "elasticsearch", "kafka-python",
    "celery", "boto3",
    # .NET / NuGet — this is the set that matters most for ASP.NET Core
    # projects: EF Core database providers, cache/queue/cloud clients.
    "npgsql", "npgsql.entityframeworkcore.postgresql", "mysql.data",
    "mysqlconnector", "pomelo.entityframeworkcore.mysql",
    "microsoft.entityframeworkcore.sqlserver", "microsoft.entityframeworkcore.sqlite",
    "stackexchange.redis", "mongodb.driver", "rabbitmq.client",
    "confluent.kafka", "elasticsearch.net", "nest", "awssdk.core", "awssdk.s3",
    "azure.storage.blobs", "azure.messaging.servicebus",
    # npm / JS-TS
    "pg", "mysql2", "mysql", "ioredis", "mongodb", "mongoose", "amqplib",
    "kafkajs", "aws-sdk", "@aws-sdk/client-s3", "@elastic/elasticsearch",
    # Java / Maven-Gradle
    "org.postgresql:postgresql", "mysql:mysql-connector-java",
    "redis.clients:jedis", "org.mongodb:mongo-java-driver",
    "com.rabbitmq:amqp-client", "org.apache.kafka:kafka-clients",
    "software.amazon.awssdk:s3",
    # Go
    "github.com/lib/pq", "github.com/go-redis/redis",
    "go.mongodb.org/mongo-driver", "github.com/streadway/amqp",
}


def estimate_hardware_requirements(
    dependencies: List[Dict[str, Any]],
    analysis_partial: Dict[str, Any],
) -> Dict[str, Any]:
    """A frankly-labeled ESTIMATE (not a guarantee) of what it'd take to run
    this project, based only on: which heavy dependencies were detected,
    and how large the codebase is. This is meant to give a reasonable
    starting point for a "hardware requirements" slide/answer, not a
    precise spec — that's stated explicitly in the output so it's never
    presented as more authoritative than it is.
    """
    dep_names_lower = {d["name"].lower() for d in dependencies}

    gpu_hits = sorted(dep_names_lower & _GPU_HEAVY_DEPS)
    data_hits = sorted(dep_names_lower & _DATA_HEAVY_DEPS)
    service_hits = sorted(dep_names_lower & _EXTERNAL_SERVICE_DEPS)

    total_files = analysis_partial.get("total_files", 0)
    total_lines = analysis_partial.get("total_lines", 0)

    estimated_min_ram_gb = 4
    if data_hits:
        estimated_min_ram_gb = max(estimated_min_ram_gb, 8)
    if gpu_hits:
        estimated_min_ram_gb = max(estimated_min_ram_gb, 16)
    if total_files > 500 or total_lines > 100_000:
        estimated_min_ram_gb = max(estimated_min_ram_gb, 8)

    notes = []
    if gpu_hits:
        notes.append(
            f"Detected GPU-accelerated ML/DL libraries ({', '.join(gpu_hits)}) — a CUDA-capable "
            "GPU is recommended for training or inference at reasonable speed; it will still run "
            "on CPU-only hardware, just considerably slower."
        )
    if data_hits:
        notes.append(
            f"Detected data-processing libraries ({', '.join(data_hits)}) — more RAM helps when "
            "working with larger datasets in memory."
        )
    if service_hits:
        notes.append(
            f"Detected external service client libraries ({', '.join(service_hits)}) — running "
            "this project fully likely requires those external services (e.g. a database or cache) "
            "in addition to the application code itself."
        )
    if not (gpu_hits or data_hits or service_hits):
        notes.append(
            "No GPU-heavy, big-data, or external-database dependencies were detected in the parsed "
            "manifests — this project looks light enough to run on a typical development machine "
            "(a few GB of RAM, no GPU required)."
        )

    return {
        "estimated_min_ram_gb": estimated_min_ram_gb,
        "gpu_recommended": bool(gpu_hits),
        "gpu_related_dependencies": gpu_hits,
        "data_heavy_dependencies": data_hits,
        "external_service_dependencies": service_hits,
        "notes": notes,
        "is_heuristic": True,  # always surface this alongside the estimate
    }


def estimate_complexity(
    analysis_partial: Dict[str, Any],
    dependencies: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """A lightweight, transparent complexity estimate built from static
    counts (files, lines, symbols, modules, import edges, dependencies) —
    not a real cyclomatic-complexity analyzer, but enough to give an
    honest, explainable sense of project scale for a "complexity" slide or
    chat answer. The thresholds and every count that produced the verdict
    are returned alongside it so the reasoning is inspectable, not just
    asserted.
    """
    total_files = analysis_partial.get("total_files", 0)
    total_lines = analysis_partial.get("total_lines", 0)
    symbol_count = len(analysis_partial.get("symbols", []))
    module_count = len(analysis_partial.get("main_modules", []))
    import_edge_count = len(analysis_partial.get("imports", []))
    dependency_count = len(dependencies)

    if total_lines < 1_000 and symbol_count < 50:
        level = "Low"
    elif total_lines < 10_000 and symbol_count < 300:
        level = "Medium"
    elif total_lines < 50_000 and symbol_count < 1_500:
        level = "High"
    else:
        level = "Very High"

    return {
        "level": level,
        "total_files": total_files,
        "total_lines": total_lines,
        "symbol_count": symbol_count,
        "module_count": module_count,
        "import_edge_count": import_edge_count,
        "dependency_count": dependency_count,
        "is_heuristic": True,
    }


_CALL_STOPWORDS = {
    "if", "for", "while", "switch", "catch", "return", "print", "len", "str", "int",
    "float", "bool", "dict", "list", "set", "tuple", "super", "self", "this", "new",
    "console", "require", "import", "def", "class", "function", "async", "await",
    "true", "false", "none", "null", "and", "or", "not", "in", "is", "with", "as",
    "try", "except", "finally", "elif", "else", "raise", "yield", "lambda",
}


def _symbol_key(symbol: Dict[str, Any]) -> str:
    return f"{symbol['file']}:{symbol['name']}:{symbol['line']}"


def extract_relations(files: List[Dict[str, Any]], symbols: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Best-effort, regex-based relations between symbols across the whole project:

    - "extends": a class/interface symbol -> the base class/interface it declared
      (resolved by matching the recorded base name against a known class symbol,
      project-wide, so a subclass in one file correctly links to a base class
      defined in another file).
    - "calls": a function/method symbol -> another function/method/class whose
      name appears as a call (`name(`) inside that symbol's body. The body is
      approximated as the source lines between this symbol's definition and the
      next same-file symbol definition (or end of file). This is a heuristic,
      not a full parser, so it favors precision over completeness: it only
      links to names that are themselves known project symbols.
    """

    relations: List[Dict[str, Any]] = []

    by_name: Dict[str, List[Dict[str, Any]]] = {}
    for symbol in symbols:
        by_name.setdefault(symbol["name"], []).append(symbol)

    # --- extends -----------------------------------------------------------
    for symbol in symbols:
        for base_name in symbol.get("bases", []):
            for target in by_name.get(base_name, []):
                if target is symbol:
                    continue
                relations.append({
                    "type": "extends",
                    "source": _symbol_key(symbol),
                    "target": _symbol_key(target),
                })

    # --- calls ---------------------------------------------------------------
    content_by_path = {f["path"]: f.get("content", "") for f in files if f.get("content")}
    symbols_by_file: Dict[str, List[Dict[str, Any]]] = {}
    for symbol in symbols:
        if symbol["type"] in {"function", "method"}:
            symbols_by_file.setdefault(symbol["file"], []).append(symbol)

    call_pattern = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")

    for file_path, file_symbols in symbols_by_file.items():
        content = content_by_path.get(file_path, "")
        if not content:
            continue
        lines = content.splitlines()
        ordered = sorted(file_symbols, key=lambda s: s["line"])
        for i, symbol in enumerate(ordered):
            start = symbol["line"]
            end = ordered[i + 1]["line"] - 1 if i + 1 < len(ordered) else len(lines)
            body = "\n".join(lines[start:end])
            seen_targets = set()
            for match in call_pattern.finditer(body):
                name = match.group(1)
                lname = name.lower()
                if lname in _CALL_STOPWORDS or name == symbol["name"]:
                    continue
                for target in by_name.get(name, []):
                    if target is symbol:
                        continue
                    key = _symbol_key(target)
                    if key in seen_targets:
                        continue
                    seen_targets.add(key)
                    relations.append({
                        "type": "calls",
                        "source": _symbol_key(symbol),
                        "target": key,
                    })

    return relations


def detect_relation_issues(
    files: List[Dict[str, Any]],
    imports: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Best-effort detection of real structural problems in how the
    project's files relate to each other:

    - Circular imports (A imports B imports ... imports A)
    - "Unresolved" internal imports — an import that LOOKS like it's meant
      to point at another file in this project (its top-level segment
      matches a real folder/file in the project) but no matching file was
      found, which often indicates a typo, a moved/renamed file, or a
      genuinely broken import.
    - Orphaned files — files nothing else in the project imports, and
      which aren't an entry point or a test file, which can indicate dead
      code or a file that's no longer wired into the project.

    This is regex/heuristic-based (matching analyzer.py's overall
    approach), not a real import resolver — it can both miss real issues
    and occasionally flag something that isn't actually broken (e.g. a
    dynamic import it can't see). Every list returned is labeled as a
    heuristic for that reason.
    """
    file_paths = [f["path"] for f in files]
    file_stems: Dict[str, str] = {}
    dotted_to_file: Dict[str, str] = {}

    for f in files:
        p = Path(f["path"])
        file_stems.setdefault(p.stem, f["path"])
        if p.suffix == ".py":
            dotted_to_file[".".join(p.with_suffix("").parts)] = f["path"]

    project_top_levels = {Path(fp).parts[0] for fp in file_paths if len(Path(fp).parts) > 1}
    project_top_levels |= set(file_stems.keys())

    edges: List[Tuple[str, str]] = []
    unresolved: List[Dict[str, Any]] = []
    seen_unresolved = set()

    for imp in imports:
        src_file = imp.get("file", "")
        module = imp.get("module", "")
        if not src_file or not module:
            continue

        resolved_file = None
        if module in dotted_to_file:
            resolved_file = dotted_to_file[module]
        else:
            last_segment = module.split(".")[-1].split("/")[-1]
            if last_segment in file_stems and file_stems[last_segment] != src_file:
                resolved_file = file_stems[last_segment]

        if resolved_file:
            edges.append((src_file, resolved_file))
            continue

        # Only flag as "unresolved" if the import LOOKS internal (its
        # top-level segment matches something real in this project) —
        # otherwise this would misflag ordinary third-party/stdlib imports
        # (requests, os, numpy, ...) as broken.
        top_segment = module.split(".")[0].split("/")[0]
        if top_segment in project_top_levels:
            key = (src_file, module)
            if key not in seen_unresolved:
                seen_unresolved.add(key)
                unresolved.append({"file": src_file, "module": module, "line": imp.get("line", 0)})

    # Circular import detection: DFS over the resolved-edges graph.
    graph: Dict[str, List[str]] = {}
    for a, b in edges:
        graph.setdefault(a, []).append(b)

    unique_cycles: List[List[str]] = []
    seen_cycle_sets = set()

    def _dfs(node: str, path: List[str], visited_global: set) -> None:
        if node in path:
            cycle = path[path.index(node):] + [node]
            key = frozenset(cycle)
            if len(key) > 1 and key not in seen_cycle_sets:
                seen_cycle_sets.add(key)
                unique_cycles.append(cycle)
            return
        if node in visited_global or len(path) > 12:  # guard against pathological/huge graphs
            return
        visited_global.add(node)
        for neighbor in graph.get(node, []):
            _dfs(neighbor, path + [node], visited_global)

    global_visited: set = set()
    for node in list(graph.keys())[:500]:  # cap work on very large projects
        _dfs(node, [], global_visited)

    circular_chains = [
        " -> ".join(Path(p).name for p in cycle) for cycle in unique_cycles[:20]
    ]

    # Orphaned files: nothing imports them, they're not an entry point,
    # and they don't look like tests/config.
    imported_targets = {b for _, b in edges}
    entry_points = set(detect_entry_points(files))
    code_suffixes = {".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".cs", ".cpp", ".c", ".rb", ".php"}

    orphaned_files = []
    for f in files:
        path = f["path"]
        p = Path(path)
        if p.suffix not in code_suffixes:
            continue
        if path in imported_targets or path in entry_points:
            continue
        lower_parts = [part.lower() for part in p.parts]
        if p.stem.lower().startswith("test_") or p.stem.lower().endswith("_test") or "test" in lower_parts or "tests" in lower_parts:
            continue
        if p.stem in ("__init__", "setup", "conftest"):
            continue
        orphaned_files.append(path)

    return {
        "circular_import_chains": circular_chains,
        "unresolved_internal_imports": unresolved[:50],
        "orphaned_files": orphaned_files[:30],
        "is_heuristic": True,
    }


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
    relations = extract_relations(files, all_symbols)
    relation_issues = detect_relation_issues(files, all_imports)
    dependencies = parse_dependencies(files)

    partial = {
        "total_files": len(files),
        "total_lines": sum(file.get("line_count", 0) for file in files),
        "symbols": all_symbols,
        "main_modules": detect_main_modules(files),
        "imports": all_imports,
    }

    return {
        "total_files": len(files),
        "readable_files": sum(1 for file in files if file.get("was_read")),
        "total_lines": sum(file.get("line_count", 0) for file in files),
        "languages": dict(language_counter.most_common()),
        "extensions": dict(extension_counter.most_common()),
        "symbols": all_symbols,
        "imports": all_imports,
        "relations": relations,
        "relation_issues": relation_issues,
        "symbols_by_type": dict(symbols_by_type.most_common()),
        "entry_points": detect_entry_points(files),
        "dependency_files": detect_dependency_files(files),
        "main_modules": detect_main_modules(files),
        # Actual parsed dependency names/versions (not just manifest file
        # paths), plus heuristic hardware/complexity estimates derived from
        # them — see parse_dependencies/estimate_hardware_requirements/
        # estimate_complexity docstrings for what these are and aren't.
        "dependencies": dependencies,
        "hardware_requirements": estimate_hardware_requirements(dependencies, partial),
        "complexity": estimate_complexity(partial, dependencies),
    }
