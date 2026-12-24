"""Fixed-rate client workers with atomic configuration replacement."""

import logging
import threading
import time
from math import ceil

from .qbittorrent import LoginFailure

log = logging.getLogger(__name__)


def next_tick(due, finished, interval):
    return due + max(1, ceil((finished - due) / interval)) * interval


def run_client(client, stop, clock=time.monotonic):
    due = clock()
    interval = client.schedule.interval
    try:
        while not stop.is_set():
            delay = due - clock()
            if delay > 0:
                stop.wait(min(delay, threading.TIMEOUT_MAX))
                continue
            backoff = 0
            try:
                if not client.execute(persistent=True):
                    log.error("Client %s reported failed actions", client.name)
            except LoginFailure as exc:
                backoff = 300
                log.error("%s: %s; backing off for five minutes", client.name, exc)
            except Exception as exc:
                log.error("%s: %s", client.name, exc)
                log.debug("Client failure", exc_info=True)
            due = next_tick(due, clock() + backoff, interval)
    finally:
        client.close()


class Runner:
    def __init__(self, clients):
        self.stop_event = threading.Event()
        self.threads = [
            threading.Thread(target=run_client, args=(c, self.stop_event), name=f"client-{c.name}")
            for c in clients
        ]

    def start(self):
        for thread in self.threads:
            thread.start()

    def stop(self):
        self.stop_event.set()
        for thread in self.threads:
            if thread.ident is not None:
                thread.join()

    def healthy(self):
        return all(thread.is_alive() for thread in self.threads)


def serve(load):
    """Run validated generations in the foreground. Called on the main thread."""
    import queue
    import signal

    signals = queue.SimpleQueue()
    stopping = False
    reload_signal = getattr(signal, "SIGHUP", None)

    def notify(number, frame):
        # Never take application locks or do cleanup in a signal handler.
        nonlocal stopping
        if number != reload_signal:
            stopping = True
        signals.put(number)

    previous = {}
    runner = None
    try:
        for number in (signal.SIGINT, signal.SIGTERM, reload_signal):
            if number is not None:
                previous[number] = signal.signal(number, notify)
        runner = Runner(load())
        if not stopping:
            runner.start()
        while not stopping:
            try:
                number = signals.get(timeout=1)
            except queue.Empty:
                if not runner.healthy():
                    raise RuntimeError("A client worker stopped unexpectedly") from None
                continue
            if number != reload_signal or stopping:
                break
            try:
                replacement = Runner(load())
            except Exception as exc:
                log.error("Reload rejected; keeping current configuration: %s", exc)
                continue
            runner.stop()
            runner = replacement
            if not stopping:
                runner.start()
                log.info("Configuration reloaded")
    finally:
        if runner is not None:
            log.info("Stopping; finishing active evaluations")
            runner.stop()
        for number, handler in previous.items():
            signal.signal(number, handler)
    return 0
