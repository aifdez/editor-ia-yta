"""En el Editor IA (un ordenador personal) no hace falta limitar conversiones simultáneas: sin candado."""
import contextlib


@contextlib.contextmanager
def camera_slot():
    yield
