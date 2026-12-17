import logging
from inspect import signature
from ast import parse, walk, Call, Attribute
from pathlib import Path

from hindsight_client import Hindsight
from app.core.logging import RedactedFormatter
from app.core.config import Settings


def test_log_formatting_redacts_configured_values():
    marker = "test-marker-for-formatter"
    record = logging.LogRecord("app", logging.ERROR, "", 1, "Provider %s", (marker,), None)
    output = RedactedFormatter([marker, ""]).format(record)
    assert marker not in output and "[redacted]" in output
    assert marker not in repr(Settings(_env_file=None, GROQ_API_KEY=marker))


def test_installed_hindsight_method_contract():
    path = Path(__file__).resolve().parents[1] / "app/services/hindsight_service.py"
    methods = set()
    for call in walk(parse(path.read_text(encoding="utf-8"))):
        if not isinstance(call, Call) or not isinstance(call.func, Attribute):
            continue
        if getattr(call.func.value, "attr", "") != "_client":
            continue
        methods.add(call.func.attr)
        signature(getattr(Hindsight, call.func.attr)).bind(None, **{kw.arg: None for kw in call.keywords})
    assert {"acreate_bank", "aretain", "arecall", "areflect", "alist_memories"} <= methods
