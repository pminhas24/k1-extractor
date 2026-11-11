"""Packaged-app entrypoint must not crash if the default port (5000) is already
taken -- important once there's no terminal for the user to read an error from."""
import socket

from app import _find_free_port


def test_returns_preferred_port_when_free():
    # Bind and release immediately so the port is very likely free.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        free_port = s.getsockname()[1]

    assert _find_free_port(free_port) == free_port


def test_falls_back_when_preferred_port_taken():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    taken_port = blocker.getsockname()[1]
    try:
        result = _find_free_port(taken_port)
        assert result != taken_port
        assert result > 0
    finally:
        blocker.close()
