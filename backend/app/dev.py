"""Development server with auto-reload: `uv run python -m app.dev [--port 8000]`.

`uvicorn --reload` restarts on Windows by sending Ctrl+C to the old server and then waits for it
without a limit. The signal is lost when the server runs in the background or logs to a file, so
the old code keeps running. Here the old server is told to stop through an event and is killed if
it does not finish in time (an interrupted indexing job is retried by the outbox worker).
"""

import argparse
import multiprocessing
import socket
import threading
from functools import partial
from multiprocessing.synchronize import Event
from pathlib import Path

import uvicorn
from uvicorn._subprocess import get_subprocess
from uvicorn.supervisors.watchfilesreload import WatchFilesReload

STOP_SECONDS = 10


def serve(config: uvicorn.Config, stop: Event, sockets: list[socket.socket] | None = None) -> None:
    """Runs in the child process."""
    server = uvicorn.Server(config)

    def wait_for_stop() -> None:
        stop.wait()
        server.should_exit = True

    threading.Thread(target=wait_for_stop, daemon=True).start()
    server.run(sockets=sockets)


class Reloader(WatchFilesReload):
    def __init__(self, config: uvicorn.Config, sockets: list[socket.socket]) -> None:
        self.stop = multiprocessing.get_context("spawn").Event()
        super().__init__(config, partial(serve, config, self.stop), sockets)

    def _stop_server(self) -> None:
        self.stop.set()
        self.process.join(STOP_SECONDS)
        if self.process.is_alive():
            self.process.kill()
            self.process.join()

    def restart(self) -> None:
        self._stop_server()
        self.stop.clear()
        self.process = get_subprocess(self.config, self.target, self.sockets)
        self.process.start()

    def shutdown(self) -> None:
        self._stop_server()
        for sock in self.sockets:
            sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.dev")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload-dir", default=str(Path(__file__).parent))
    args = parser.parse_args()
    config = uvicorn.Config(
        "app.main:app",
        port=args.port,
        reload=True,
        reload_dirs=[args.reload_dir],
        timeout_graceful_shutdown=5,  # do not wait for an open chat stream
    )
    Reloader(config, [config.bind_socket()]).run()


if __name__ == "__main__":
    main()
