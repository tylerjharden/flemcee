from __future__ import annotations

from base64 import b64decode, b64encode
import pickle
import threading
from typing import Any, Callable, Optional

from flapi._consts import MessageStatus
from flapi.client.base_client import FlapiBaseClient
from flapi.errors import FlapiServerError


def _pickle_eval(
    client_id: int,
    status_code: int,
    msg_data: Optional[bytes],
    context: Any,
) -> tuple[int, bytes]:
    """
    Server-side handler for eval messages using pickle encoding.
    """
    import pickle  # noqa: F811
    from base64 import b64decode, b64encode  # noqa: F811

    assert msg_data is not None
    source = b64decode(msg_data).decode()

    try:
        result = eval(source, globals(), context.scope)
    except Exception as exc:  # pragma: no cover - handled on client
        return (1, b64encode(pickle.dumps(exc)))

    return (0, b64encode(pickle.dumps(result)))


class FlemceeFlapiClient:
    def __init__(self, req_port: str, res_port: str) -> None:
        self._req_port = req_port
        self._res_port = res_port
        self._client: Optional[FlapiBaseClient] = None
        self._eval_message: Optional[Callable[[bytes], Any]] = None
        self._lock = threading.RLock()
        self._stdout_lock = threading.Lock()
        self._stdout_buffer: list[str] = []

    def _stdout_callback(self, text: str) -> None:
        with self._stdout_lock:
            self._stdout_buffer.append(text)

    def _drain_stdout(self) -> str:
        with self._stdout_lock:
            if not self._stdout_buffer:
                return ""
            output = "".join(self._stdout_buffer)
            self._stdout_buffer.clear()
            return output

    def is_connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    def connect(self, force: bool = False) -> None:
        with self._lock:
            if self.is_connected() and not force:
                return
            self.close()
            client = FlapiBaseClient(stdout_callback=self._stdout_callback)
            client.open(self._req_port, self._res_port)
            client.hello()
            eval_message = client.register_message_type(
                _pickle_eval
            )
            self._client = client
            self._eval_message = eval_message

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()
            self._client = None
            self._eval_message = None
            self._stdout_buffer.clear()

    def version(self) -> Optional[tuple[int, int, int]]:
        with self._lock:
            if not self.is_connected():
                return None
            return self._client.version_query() if self._client else None

    def exec(self, code: str) -> str:
        with self._lock:
            if not self.is_connected():
                self.connect()
            assert self._client is not None
            self._drain_stdout()
            self._client.exec(code)
            return self._drain_stdout()

    def eval(self, expression: str) -> tuple[Any, str]:
        with self._lock:
            if not self.is_connected():
                self.connect()
            assert self._client is not None
            assert self._eval_message is not None
            self._drain_stdout()
            result = self._eval_message(b64encode(expression.encode()))
            if result.status_code == MessageStatus.ERR:
                raise pickle.loads(b64decode(result.additional_data))
            if result.status_code == MessageStatus.OK:
                value = pickle.loads(b64decode(result.additional_data))
                return value, self._drain_stdout()
            raise FlapiServerError(b64decode(result.additional_data).decode())
