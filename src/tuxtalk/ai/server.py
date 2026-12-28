"""The local AI's server: llama-server kept running while a feature that
uses it is on, and asked over HTTP on 127.0.0.1 with a key only this user
can read. What it's asked, and what's done with the answers, is the
features' own (ai_cleanup).

The server lets the model go after a while without a request, so a game gets
the graphics memory back (llama-server's --sleep-idle-seconds), and loads it
again for the next one. The load runs on a thread of its own: a request waits
for it only so long (giving_up_when).
"""
import contextlib
import http.client
import json
import os
import secrets
import subprocess
import threading
import time
import urllib.request

from tuxtalk.ai import download as ai_download
from tuxtalk import engine_process
from tuxtalk.logger import setup_logger

logger = setup_logger(__name__)

# A server that doesn't come up in time, or ends while starting, is stopped
# and tried again on a request at least this long after, a few times a
# session: a model on a slow disk loads faster the second time, from memory.
_RETRY_AFTER_S = 60
_MAX_FAILED_STARTS = 3
# Without a request for this long, the server lets its model go: as long as
# Power Saving gives the speech model by default. Shorter frees the graphics
# card sooner, but makes more requests wait the seconds a load takes (4 to
# 11 s measured on a busy computer).
_SLEEP_AFTER_IDLE_S = 300
# For the warm-up, and the same chat after a sleep, which waits for the model
# to load first.
_WARM_UP_TIMEOUT_S = 60
# How often a request waiting for the model looks whether it still should.
_POLL_S = 0.1
# For asking whether the model rests, which a working server answers at once.
_ASK_TIMEOUT_S = 2

# The dictation the thread works on (giving_up_when).
_thread = threading.local()


@contextlib.contextmanager
def giving_up_when(message, overtaken=None):
    """Requests made on this thread inside stop waiting for a resting model
    once *message* (recording_state.Message) is cancelled, so Esc frees the
    dictation worker at once, or once *overtaken*() says something else
    waits for it. They share the dictation's wait, kept on the message:
    three corrections, or phrases, must not hold the words three times as
    long."""
    outer = getattr(_thread, "message", None), getattr(_thread, "overtaken", None)
    _thread.message, _thread.overtaken = message, overtaken
    try:
        yield
    finally:
        _thread.message, _thread.overtaken = outer


def gave_up() -> bool:
    """Whether this thread's dictation is cancelled (giving_up_when): its
    request came to nothing on purpose, which needs no notice."""
    message = getattr(_thread, "message", None)
    return message is not None and message.cancelled


def _overtaken() -> bool:
    overtaken = getattr(_thread, "overtaken", None)
    return overtaken is not None and overtaken()


def _engine_processes():
    """(pid, parent pid) of every running llama-server from our engine folder."""
    return engine_process.processes_of(ai_download.server_binary())


def kill_orphaned_engines() -> int:
    """Kill engines whose TuxTalk service is gone. Returns how many."""
    return engine_process.kill_orphans(_engine_processes(), engine_process.is_talktype_process,
                                       "AI engine")


def _engine_libraries(binary):
    """The library path for the AI engine: its own folder, and TuxTalk's
    OpenSSL 3 when the system has none, since llama.cpp's build links
    libssl.so.3 (Fedora 45 has only OpenSSL 4)."""
    from tuxtalk import BUNDLED_OPENSSL_DIR, USING_BUNDLED_OPENSSL
    folders = [os.path.dirname(binary)]
    if USING_BUNDLED_OPENSSL:
        folders.append(os.path.normpath(BUNDLED_OPENSSL_DIR))
    return ":".join(folders)


class AIServer:
    """A llama-server process and the requests sent to it.

    *warm_up* is the chat sent once before it counts as ready: the first
    request pays one-time setup (GPU shader compilation, filling the prompt
    cache) of up to several seconds, which this keeps off the user's first
    real one.
    """

    def __init__(self, warm_up, model_setting=None, on_busy=None):
        """Nothing runs until start(). *model_setting*: the ai_model setting
        live_settings applied (None: the saved one), so the server runs the
        model it decided on (ai_download.model_path). *on_busy* is told True
        as each request goes out and False once it's answered or failed, for
        the indicator's AI working look (ai_working)."""
        self._model_setting = model_setting
        self._warm_up = warm_up
        self._on_busy = on_busy or (lambda busy: None)
        self._proc = None
        self._port = None
        self._key = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._loading = None            # the thread loading a resting model
        self._loading_lock = threading.Lock()
        self._launcher = engine_process.Launcher("ai-engine")
        self._stopped = False
        self._failed_starts = 0
        self._failed_at = None          # time.monotonic() of the last failed start

    def start(self, _replacing=None):
        """Start the server in the background. Returns immediately.
        *_replacing* is a server that exited: started again only if it is
        still this engine's (not stopped, nor restarted, meanwhile)."""
        with self._lock:
            if self._stopped or (_replacing is not None and self._proc is not _replacing):
                return
            self._failed_at = None
            if self._proc and self._proc.poll() is None:
                return
            if not ai_download.is_installed(self._model_setting):
                logger.warning("The AI is on but its download is missing; skipping")
                return
            kill_orphaned_engines()
            self._ready.clear()
            self._port = engine_process.free_port()
            # A random key, so other users' programs can't use the engine. It
            # goes in the environment, which only this user can read: every
            # user can read a command line (/proc/<pid>/cmdline). This user's
            # own programs can read either, and are trusted anyway.
            self._key = secrets.token_hex(16)
            binary = ai_download.server_binary()
            command, env = engine_process.parent_death_command(
                # 4096 tokens: room for a voice edit (ai_cleanup.MAX_EDIT_CHARS
                # of text and the rewrite); one slot, so it is all one request's.
                # -ngl auto lets llama.cpp's fit put on the graphics card as many
                # layers as its free memory holds (1 GB kept spare) and run the
                # rest on the processor: forced to "all", the 3 GB model failed
                # to start on a 4 GB card already holding Whisper.
                [binary, "-m", ai_download.model_path(self._model_setting),
                 "--host", "127.0.0.1", "--port", str(self._port),
                 "-c", "4096", "-np", "1", "--jinja", "-ngl", "auto", "--no-webui",
                 # Loading again sizes to the card's free memory anew, as
                 # the start did.
                 "--sleep-idle-seconds", str(_SLEEP_AFTER_IDLE_S)],
                {**os.environ, "LD_LIBRARY_PATH": _engine_libraries(binary),
                 "LLAMA_API_KEY": self._key})
            proc = self._proc = self._launcher.popen(command, stdout=subprocess.DEVNULL,
                                                     stderr=subprocess.PIPE, env=env)
            output = engine_process.OutputTail(proc.stderr)
            logger.info(f"AI engine starting (pid {proc.pid})")
        # The process started here, not self._proc read again: a stop() just
        # after the lock is let go would hand the waiter None.
        threading.Thread(target=self._wait_until_ready, args=(proc, output), daemon=True).start()

    def _wait_until_ready(self, proc, output, limit=90):
        """Wait for the server *proc* to answer, warm it up, then mark it
        ready, unless it was stopped (or replaced) meanwhile. *output* is
        what it printed (engine_process.OutputTail)."""
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if self._proc is not proc:
                return                  # turned off while starting
            if proc.poll() is not None:
                self._start_failed(proc, "AI engine exited during startup"
                                   + engine_process.launch_failure(proc.returncode, output))
                return
            if not engine_process.answers(self._port, proc.pid):
                time.sleep(0.25)
                continue
            started = time.monotonic()
            answered = self._post(self._warm_up, 200, timeout=_WARM_UP_TIMEOUT_S,
                                  what="AI warm-up")
            with self._lock:
                if self._proc is not proc:
                    return              # stopped during the warm-up: no answer was expected
                self._ready.set()
            if answered is None:
                logger.warning("AI engine warm-up got no answer; the first request "
                               "may be slow")
            logger.info(f"AI engine ready (warm-up took {time.monotonic() - started:.1f}s)")
            return
        self._start_failed(proc, f"AI engine did not become ready within {limit} s")

    def _start_failed(self, proc, why):
        """Let go of *proc*, a server that didn't come up, unless it was
        stopped or replaced meanwhile. Kept, it would hold its memory all
        session and never count as ready, and nothing would start another."""
        with self._lock:
            if self._proc is not proc:
                return
            self._proc = None
            self._failed_starts += 1
            self._failed_at = time.monotonic()
        engine_process.stop(proc)
        if self._failed_starts < _MAX_FAILED_STARTS:
            logger.error(f"{why}; stopped it, and a request from {_RETRY_AFTER_S} s on "
                         "tries again")
        else:
            logger.error(f"{why}; not trying again until the AI is turned off and on")

    def stop(self):
        """Stop the server for good; a start still under way gives up."""
        with self._lock:
            proc, self._proc = self._proc, None
            self._stopped = True
            self._ready.clear()
        if engine_process.stop(proc):
            logger.info("AI engine stopped")
        self._launcher.close()

    def _restart_if_exited(self):
        """A server that died after it was ready (out of memory, a graphics
        driver reset) is started again, and so, a while later, is one that
        never came up (_start_failed); otherwise every request would fail
        until the option was turned off and on."""
        proc = self._proc
        if proc is None:
            if self._retry_due():
                logger.info("Starting the AI engine again after it failed to start")
                self.start()
            return
        if not self._ready.is_set() or proc.poll() is None:
            return
        logger.warning(f"AI engine exited (code {proc.returncode}); starting it again")
        self._ready.clear()
        self.start(_replacing=proc)

    def _retry_due(self) -> bool:
        failed_at = self._failed_at
        return (failed_at is not None and self._failed_starts < _MAX_FAILED_STARTS
                and time.monotonic() - failed_at >= _RETRY_AFTER_S)

    def starting(self) -> bool:
        """Whether a start or a wake is under way: llama-server sizes itself
        to the graphics card's free memory then (-ngl auto), so work on the
        card that can wait, waits."""
        return self._proc is not None and (not self._ready.is_set() or self._is_loading())

    def is_ready(self) -> bool:
        """True once the server has answered its warm-up and is still running."""
        self._restart_if_exited()
        return self._ready.is_set()

    def wake(self) -> None:
        """Start loading the model if the server let it go, without waiting:
        for a request that is sure to come."""
        if self.is_ready():
            self._load_if_asleep()

    def _load_if_asleep(self, ask_timeout=_ASK_TIMEOUT_S):
        """The thread loading the model again, started now if the server is
        asleep and none runs yet; None when the model is there, or no thread
        could be started (the request that follows then loads it). While one
        runs, the server isn't asked whether it rests: it answers only once
        the model is loaded, and the warm-up may still be under way."""
        with self._loading_lock:
            if not self._is_loading():
                if not self._asleep(ask_timeout):
                    return None
                logger.info("Loading the AI's model again after a rest")
                # The warm-up chat does the loading, as the prompt cache it
                # fills went with the model.
                loading = threading.Thread(
                    target=self._post, daemon=True, name="tt-ai-load",
                    args=(self._warm_up, 200, _WARM_UP_TIMEOUT_S, "AI wake-up"))
                try:
                    loading.start()
                except RuntimeError as e:      # the system has no thread to give
                    logger.warning(f"Couldn't load the AI's model ahead: {e}")
                    return None
                self._loading = loading
            return self._loading

    def _is_loading(self) -> bool:
        return self._loading is not None and self._loading.is_alive()

    def wait_for_model(self, limit) -> bool:
        """Wait for a resting model to load, at most *limit* seconds less
        what this dictation has waited already; False when the server isn't
        ready, the model isn't there by then, or the wait was given up
        (giving_up_when). The load goes on for the next request."""
        if not self.is_ready():
            return False
        self._on_busy(True)
        try:
            return self._await_load(limit)
        finally:
            self._on_busy(False)

    def _await_load(self, limit) -> bool:
        """wait_for_model's wait. Asking a hung server whether it rests
        counts towards *limit* too."""
        message = getattr(_thread, "message", None)
        waited = 0.0 if message is None else message.ai_waited
        started = time.monotonic()
        deadline = started + limit - waited
        loading = self._load_if_asleep(
            min(_ASK_TIMEOUT_S, max(_POLL_S, deadline - started)))
        while (loading is not None and loading.is_alive() and self._ready.is_set()
               and not gave_up() and not _overtaken()):
            if time.monotonic() >= deadline:
                logger.warning(f"The AI's model isn't loaded after {limit:g} s; "
                               "not waiting for it")
                break
            loading.join(_POLL_S)
        if message is not None:
            message.ai_waited = waited + time.monotonic() - started
        there = loading is None or not loading.is_alive()
        return there and not gave_up() and self._ready.is_set()

    def _asleep(self, timeout) -> bool:
        """Whether the server has let its model go. Asking neither wakes it
        nor counts as use. False when it can't be told within *timeout*
        seconds: the request that follows then finds out."""
        request = urllib.request.Request(f"http://127.0.0.1:{self._port}/props",
                                         headers={"Authorization": f"Bearer {self._key}"})
        try:
            with engine_process.open_local(request, timeout=timeout) as response:
                return json.load(response)["is_sleeping"]
        except (OSError, http.client.HTTPException, ValueError, KeyError) as e:
            logger.warning(f"Couldn't ask the AI engine whether it is resting: {e}")
            return False

    def ask(self, messages, max_tokens, timeout, what, load_wait):
        """The answer's text to the chat *messages*, or None before the
        server is ready or on any problem. *what* names the request in the
        log. After a rest the model loads first, waited for at most
        *load_wait* seconds; *timeout* starts once it's there."""
        if not self.is_ready():
            return None
        self._on_busy(True)
        try:
            if not self._await_load(load_wait):
                return None
            return self._post(messages, max_tokens, timeout, what)
        finally:
            self._on_busy(False)

    def _post(self, messages, max_tokens, timeout, what):
        """Send a chat request; the answer's text, or None on any problem."""
        # Qwen3.5 thinks aloud before answering unless told not to: slower,
        # and the thinking would count against max_tokens.
        body = {"messages": messages, "temperature": 0, "max_tokens": max_tokens,
                "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}}
        request = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        # Each request's time in the log: on a slow processor one can miss
        # its *timeout*, and the words are then typed as said.
        started = time.monotonic()
        try:
            with engine_process.open_local(request, timeout=timeout) as response:
                choice = json.load(response)["choices"][0]
            took = time.monotonic() - started
            if choice.get("finish_reason") == "length":
                # Cut off at max_tokens: half a rewrite must never replace the
                # whole selection, nor half a sentence the spoken one.
                logger.warning(f"{what}: the answer was cut off after {took:.2f} s; not using it")
                return None
            logger.info(f"{what}: answered in {took:.2f} s")
            return choice["message"]["content"].strip()
        except Exception as e:
            logger.warning(f"{what} request failed after {time.monotonic() - started:.2f} s "
                           f"(the limit is {timeout} s): {e}")
            return None
