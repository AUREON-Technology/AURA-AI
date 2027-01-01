"""The words a stored log line may hold.

Looking for private details and removing them misses the one nobody thought of. So it works the other way round:
a word is kept only when AURA's own code, or this short list of technical words, says it. Everything else, a
name or a sentence someone typed, is replaced.

The code's own words are its identifiers, the texts it logs and raises, and the fixed parts of its addresses.
Comments, prompts and examples are left out, because those do hold names.
"""

from __future__ import annotations

import ast
import re
from functools import lru_cache
from pathlib import Path

__all__ = ["ALSO_NAMES", "PROPER", "Vocabulary", "code_vocabulary"]

_WORD = re.compile(r"[A-Za-z][A-Za-z]+")
_LOG_CALLS = frozenset({"debug", "info", "warning", "error", "exception", "critical", "log"})
_ROUTE_CALLS = frozenset({"get", "post", "put", "patch", "delete", "websocket", "api_route", "add_api_route"})

#: Names of products and systems that may appear with a capital inside a line.
PROPER = frozenset("""
Postgres PostgreSQL Redis Qdrant Railway GitHub Groq Claude Anthropic OpenAI OpenRouter Cloudflare Firebase Google
Android Windows Linux Python Celery Uvicorn Starlette FastAPI Pydantic Next Node React Flutter Docker Alembic
SearXNG Grafana Prometheus Paymob Fawry Ollama HuggingFace HTTP HTTPS SQL JSON SSL TLS TCP DNS URL API JWT CPU GPU
AURA GET POST PUT PATCH DELETE OPTIONS HEAD UTC UUID SSE PDF MCP OOM EOF KeyError
""".split())

#: Ordinary words that are people's names too. With a capital they are taken for a name.
ALSO_NAMES = frozenset("""
art autumn basil bill bishop brook carol chance charity chase chip christian clay cliff colt dale dawn dean drew duke earl
eve faith flora forest frank gene glen grace grant guy harmony harper heath holly hope hunter iris ivy jack jade jean jewel
joy june justice king lance major mark marshal mason max may melody mercy mike miles nick noble norm olive page paige
parker pat patience pearl penny piper pierce price prince prudence ray reed rich river rob robin rocky rose ruby rusty
sage sandy scout serenity sky skip stone sterling sue summer trinity trip violet victor wade ward warren will winter wren
""".split())

#: Words of the libraries and services around AURA that its own code never says.
_TECHNICAL = """
a about abort aborted accept accepted access acquire active after again all allocate allowed already an and answer any
application archive argument arguments as assertion async at attempt attribute auth authentication automatic await
backend background bad be because been before being below between block blocked body both broken buffer but by bytes
call called cancel cancelled cannot canceled certificate change changed character check checkpoint child choose class
clean client close closed closing code coding column columns command commit committed complete completed concurrent
conflict connect connected connecting connection connections constraint container content context continue control
copy corrupted could count create created current cursor data database date deadlock decode default deferred delete
deleted denied dependency deploy deployment descriptor detail detected detail dict did directory disabled disconnect
disconnected disk do document does done down driver drop dropped due duplicate during each empty enabled encode end ended
engine enough entry environment error errors event exceeded except exception exceptions exec execute executing exhausted
exist existing exists exit exited expected expired export external failed failing failure failures fatal fetch field file
files filter find finished first for forbidden foreign format found from full function gateway get given gone got group
had handle handler handshake has have header headers health healthy heartbeat held hint host hostname if ignored import
in incoming incomplete index initialize input insert instance integer interface internal interrupt interrupted into
invalid invocation is iteration it its job join key keys killed large last later left length less level library limit line list
listen listening load loaded loading local lock locked log long lost main malformed many match max maximum memory
message method migration minimum missing mode model module more most mount move must name network new next no nodes none
normal not nothing notice null number object of off offset ok old on once one online only open opened operation option
or order other out output over overflow overlap own owner packet page parameter parent parse part password path payload
peer pending per permission pid ping pipe pipeline please pong pool port possible prepared present previous primary
process processes processing protocol provided provider proxy publish queue queued quota raised ran range rate reached read
reading ready reason received recent recovery redirect reference refused region register reject rejected relation release
reload remaining remote remove removed replica reply request requested requests required reserved reset resolve resource
response restart restarted restarting result retries retry retrying return returned returning revoked role rollback root route
row rows run running runtime same save schedule scheduled schema script second seconds secret section send sent serialize
server service session set setting should shutdown shut shutting signal signature size skip skipped slow slots small so
socket some source space specified stack stale start started starting state statement status step still stop stopped
stopping storage store stream string subscribe success succeeded such syntax system table task tasks temporary
terminate terminated terminating text than that the their them then there these they this thread threads through time timed timeout
times to token tokens too total transaction transport tried trigger true try trying type unable unauthorized unavailable
undefined under unexpected unhealthy unique unknown unless unprocessable unreachable unsupported until up update updated
upstream usage use used using value values variable version violates wait waiting warm warning was we were when where which
while will with within without worker workers would write writing written wrong yet zero
autovacuum vacuum analyze checkpointer backends superuser wal postmaster archiver redo lsn cron nginx stderr stdout
asyncio asyncpg sqlalchemy httpx httpcore uvicorn starlette fastapi pydantic celery kombu amqp billiard redis qdrant grpc
ssl tls tcp dns http https url uri json utf sql html css api jwt oauth cors csrf sse gzip cpu gpu oom eof errno
"""


class Vocabulary:
    """``knows`` ignores case; a word written with a capital in the middle of a line also has to be in
    :data:`PROPER`, or be one of the code's own compound names, because that is how people's names look."""

    def __init__(self, words: frozenset[str], names: frozenset[str] = frozenset()) -> None:
        self._words = words
        self._names = names | PROPER

    def knows(self, word: str) -> bool:
        return word.lower() in self._words

    def knows_name(self, word: str) -> bool:
        return word in self._names

    def __len__(self) -> int:
        return len(self._words)


def _texts(node: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _split(identifier: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", identifier.replace("_", " "))
    return [w.lower() for w in _WORD.findall(spaced)]


def _read(source: str, words: set[str], names: set[str]) -> None:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            words.update(_split(node.name))
        elif isinstance(node, ast.ClassDef):
            words.update(_split(node.name))
            names.add(node.name)
        elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            for text in (t for arg in node.exc.args for t in _texts(arg)):
                words.update(w.lower() for w in _WORD.findall(text))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args:
            first = _texts(node.args[0])
            if node.func.attr in _LOG_CALLS or (node.func.attr in _ROUTE_CALLS and first and first[0].startswith("/")):
                for text in first:
                    text = re.sub(r"\{[^}]*\}", " ", text)
                    words.update(w.lower() for w in _WORD.findall(text))


@lru_cache(maxsize=4)
def code_vocabulary(root: Path) -> Vocabulary:
    """Read once for each process, from the code that is running. A file that cannot be parsed is left out."""
    words = set(_TECHNICAL.split()) | {w.lower() for w in PROPER}
    names: set[str] = set()
    for path in sorted(root.rglob("*.py")):
        if "tests" in path.parts:
            continue
        try:
            _read(path.read_text(encoding="utf-8"), words, names)
        except (OSError, SyntaxError, ValueError):
            continue
    return Vocabulary(frozenset(words), frozenset(names))
