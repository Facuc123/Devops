"""Pruebas del logging JSON estructurado."""

import json
import logging
import sys
from collections.abc import Iterator
from io import StringIO
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.observability.logging import JsonFormatter, http_logger


@pytest.fixture
def salida_logs() -> Iterator[StringIO]:
    """Redirige temporalmente el logger HTTP a memoria."""
    handler = http_logger.handlers[0]
    assert isinstance(handler, logging.StreamHandler)

    salida = StringIO()
    stream_original = handler.setStream(salida)
    try:
        yield salida
    finally:
        handler.setStream(stream_original)


def buscar_log_http(salida: str, path: str) -> dict[str, Any]:
    """Busca en stdout el registro JSON correspondiente a una ruta."""
    registros = [json.loads(linea) for linea in salida.splitlines() if linea.startswith("{")]
    return next(registro for registro in registros if registro.get("path") == path)


def test_request_genera_log_json_y_request_id(
    salida_logs: StringIO,
) -> None:
    with TestClient(app) as client:
        respuesta = client.get("/health")

    log = buscar_log_http(salida_logs.getvalue(), "/health")

    assert respuesta.status_code == 200
    assert respuesta.headers["X-Request-ID"] == log["request_id"]
    assert log["level"] == "INFO"
    assert log["method"] == "GET"
    assert log["status_code"] == 200
    assert log["duration_ms"] >= 0
    assert log["timestamp"].endswith("Z")


def test_request_conserva_request_id_recibido(
    salida_logs: StringIO,
) -> None:
    with TestClient(app) as client:
        respuesta = client.get(
            "/health",
            headers={"X-Request-ID": "request-de-prueba"},
        )

    log = buscar_log_http(salida_logs.getvalue(), "/health")

    assert respuesta.headers["X-Request-ID"] == "request-de-prueba"
    assert log["request_id"] == "request-de-prueba"


def test_formatter_acepta_logs_sin_campos_http() -> None:
    registro = logging.LogRecord(
        "uvicorn.error", logging.INFO, __file__, 1, "arrancando", None, None
    )

    log = json.loads(JsonFormatter().format(registro))

    assert log["message"] == "arrancando"
    assert log["logger"] == "uvicorn.error"
    assert "path" not in log


def test_formatter_incluye_excepcion_en_un_solo_evento() -> None:
    try:
        raise ValueError("falla de prueba")
    except ValueError:
        registro = logging.LogRecord(
            "app", logging.ERROR, __file__, 1, "explotó", None, sys.exc_info()
        )

    linea = JsonFormatter().format(registro)

    assert "\n" not in linea
    assert "ValueError: falla de prueba" in json.loads(linea)["exception"]
