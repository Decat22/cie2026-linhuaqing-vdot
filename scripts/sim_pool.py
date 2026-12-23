"""Local, short-lived rendezvous for independent Fedora simulation batches.

The sender hands off the locked batch.jobs descriptor, then sleeps on the
connection. There is no polling or persistent service. The worker owns all
simulator children and closes the socket when the last batch finishes.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import selectors
import socket
import subprocess
import sys


class ExternalSimulators:
    """Watch non-pool emulators without signaling them or polling the host."""

    def __init__(self):
        self.fds = {}

    def reserve(self, selector, owned):
        """Sample affinity at scheduling events, wake on external exits."""
        found = subprocess.run(["pgrep", "-x", "emu|emu_t4"], text=True,
                               stdout=subprocess.PIPE)
        if found.returncode not in (0, 1):
            raise RuntimeError("cannot check simulator occupancy")
        busy = set()
        for pid in set(map(int, found.stdout.split())) - owned:
            try:
                # An unreaped zombie still matches pgrep and its pidfd is
                # already readable. Never keep registering it on each wakeup.
                stat = Path(f"/proc/{pid}/stat").read_text()
                if stat.rsplit(")", 1)[1].split()[0] in ("Z", "X"):
                    continue
                if pid not in self.fds:
                    fd = os.pidfd_open(pid)
                    self.fds[pid] = fd
                    selector.register(fd, selectors.EVENT_READ, self)
                for thread in Path(f"/proc/{pid}/task").iterdir():
                    try:
                        busy.update(os.sched_getaffinity(int(thread.name)))
                    except ProcessLookupError:
                        pass
            except (FileNotFoundError, ProcessLookupError):
                continue
        return set(map(str, busy))

    def exited(self, fd):
        pid = next(pid for pid, handle in self.fds.items() if handle == fd)
        del self.fds[pid]


@contextmanager
def registry(directory):
    # Serialize listener creation and last-client shutdown with new arrivals.
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError(f"expected a private queue directory: {directory}")
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield str(directory / "queue.sock")
    finally:
        os.close(fd)


def submit(directory, lock, emu, log_path):
    with socket.socket(socket.AF_UNIX) as client:
        with registry(directory) as address:
            try:
                client.connect(address)
            except (FileNotFoundError, ConnectionRefusedError):
                Path(address).unlink(missing_ok=True)
                with socket.socket(socket.AF_UNIX) as listener, log_path.open("xb") as log:
                    listener.bind(address)
                    listener.listen()
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__).with_name("sim_batch.py")),
                         "--serve", str(listener.fileno()), str(emu)],
                        pass_fds=(listener.fileno(),), start_new_session=True,
                        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
                    client.connect(address)
            socket.send_fds(client, [b"Q"], [lock.fileno()])
            # The queued descriptor retains the exclusive flock even if the
            # sender disconnects before the worker accepts the connection.
            lock.close()
        # The worker closes each connection after publishing that batch's exit.
        return client.recv(1) == b"1"


def receive(listener, directory, idle):
    """Drain submissions. Close an idle listener atomically with the last accept."""
    with registry(directory) as address:
        while True:
            try:
                client, _ = listener.accept()
            except BlockingIOError:
                if idle:
                    Path(address).unlink(missing_ok=True)
                return
            try:
                client.settimeout(2)
                tag, descriptors, _, _ = socket.recv_fds(client, 1, 1)
                if tag != b"Q" or len(descriptors) != 1:
                    for fd in descriptors:
                        os.close(fd)
                    client.close()
                    continue
            except OSError:
                client.close()
                continue
            idle = False
            yield client, os.fdopen(descriptors[0], "r")
