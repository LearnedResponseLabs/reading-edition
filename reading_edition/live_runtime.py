"""One serial Lean evaluator per served edition, with bounded pending work and idle shutdown, or kept warm; Lean runs
here or, over ssh, on another machine."""
import atexit
from collections import OrderedDict
from concurrent.futures import Future
import hashlib
import json
import os
from pathlib import Path
import queue
import shlex
import signal
import subprocess
import threading
import time

from .live import command, read_live, recipe_hash


class Superseded(Exception):
    pass


class Offline(Exception):
    pass


DRIVER = Path(__file__).with_name('live_driver.lean')
SSH = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=20',
       '-o', 'ServerAliveCountMax=3']
# The project's own build, its package pins and its toolchain: what the remote copy must match byte for byte.
FINGERPRINT = r'''
import hashlib, os, sys
root = sys.argv[1]
h = hashlib.sha256()
for name in ("lean-toolchain", "lake-manifest.json"):
    with open(os.path.join(root, name), "rb") as f:
        h.update(name.encode() + b"\0" + hashlib.sha256(f.read()).digest())
lib = os.path.join(root, ".lake", "build", "lib", "lean")
for d, _, files in sorted(os.walk(lib)):
    for f in sorted(files):
        if f.endswith(".olean"):
            with open(os.path.join(d, f), "rb") as fh:
                h.update(os.path.relpath(os.path.join(d, f), lib).encode() + b"\0" + hashlib.sha256(fh.read()).digest())
print(h.hexdigest())
'''


def remote_destination(label):
    """The ssh destination for a `live.ssh` host label. `~/.config/reading-edition/hosts.json` (or
    READING_EDITION_HOSTS) maps labels to destinations, so a tracked edition.yaml names a host and never a login."""
    f = Path(os.environ.get('READING_EDITION_HOSTS', '~/.config/reading-edition/hosts.json')).expanduser()
    try:
        hosts = json.loads(f.read_text())
    except (OSError, ValueError):
        hosts = {}
    return hosts.get(label, label)


def remote_dir(work):
    return '.cache/reading-edition/live/' + hashlib.sha256(str(Path(work).resolve()).encode()).hexdigest()[:16]


def remote_command(project, rdir):
    """The remote side: the bundled driver in the remote project, with the remote user's elan first on PATH."""
    q = shlex.quote
    return (f'cd {q(str(project))} && export PATH="$HOME/.elan/bin:$PATH" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1'
            f' && exec lake env lean --run "$HOME"/{q(rdir)}/live_driver.lean "$HOME"/{q(rdir)}/Original.lean')


def project_fingerprint(project, dest=None):
    if dest is None:
        cmd = ['python3', '-I', '-', str(project)]
    else:
        cmd = SSH + [dest, 'python3 -I - ' + shlex.quote(str(project))]
    p = subprocess.run(cmd, input=FINGERPRINT, capture_output=True, text=True, timeout=120)
    if p.returncode:
        raise Offline('the remote Lean project could not be read' if dest else 'the Lean project could not be read')
    return p.stdout.strip()


class Driver:
    def __init__(self, project, source, work, remote=None, timeout=180, startup_timeout=540):
        self.timeout, self.startup_timeout = timeout, startup_timeout
        self.remote = remote
        self.error_log = (work / 'lean.stderr').open('ab')
        env = dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
        if remote:
            # The driver and the concatenated original go to a per-edition folder in the remote home; Lean runs in the
            # remote copy of the project, at the path `live.remote_project` names (default: the same path).
            dest, rproject = remote
            self.rdir = remote_dir(work)
            for name, data in (('live_driver.lean', DRIVER.read_bytes()), ('Original.lean', Path(source).read_bytes())):
                subprocess.run(SSH + [dest, f'mkdir -p "$HOME"/{shlex.quote(self.rdir)} && cat > "$HOME"/'
                                            f'{shlex.quote(self.rdir)}/{name}'],
                               input=data, check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=self.error_log)
            argv, cwd = SSH + [dest, remote_command(rproject, self.rdir)], None
        else:
            argv, cwd = ['lake', 'env', 'lean', '--run', str(DRIVER), str(source)], project
        self.proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=self.error_log, start_new_session=True)
        self.messages = queue.Queue()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        self.ready = False

    def _read(self):
        try:
            while line := self.proc.stdout.readline():
                self.messages.put(json.loads(line))
            self.messages.put(Offline('Lean stopped'))
        except Exception:
            self.messages.put(Offline('Lean returned an invalid response'))

    def alive(self):
        return self.proc.poll() is None

    def receive(self, timeout=None):
        try:
            answer = self.messages.get(timeout=timeout or self.timeout)
        except queue.Empty:
            raise Offline('Lean took too long') from None
        if isinstance(answer, Exception):
            raise answer
        return answer

    def wait_ready(self):
        """Loading the original takes about a minute on a quiet machine, so the first answer gets its own timeout."""
        if not self.ready:
            if not self.receive(self.startup_timeout).get('ready'):
                raise Offline('Lean could not load the original playground')
            self.ready = True

    def evaluate(self, text):
        self.wait_ready()
        self.proc.stdin.write((json.dumps({'command': text}) + '\n').encode())
        self.proc.stdin.flush()
        reply = self.receive()
        if not reply.get('ok'):
            raise Offline('Lean could not evaluate this expression')
        messages = [m['text'] for m in reply['messages'] if m['severity'] in ('info', 'information')]
        if not messages:
            raise Offline('Lean returned no output')
        result = json.loads(messages[-1])
        if result.get('kind') not in ('html', 'table', 'text'):
            raise Offline('Lean returned an unknown output type')
        return result, reply['elapsed_ns'] / 1e6

    def close(self):
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait(timeout=5)
        if self.remote:
            # Ending ssh closes Lean's stdin, but a Lean still loading reads it only when done: stop it by its path.
            # The bracket keeps the pattern from matching the remote shell that runs pkill.
            pattern = shlex.quote('[.]cache/reading-edition/live/' + self.rdir.rsplit('/', 1)[1] + '/Original[.]lean')
            try:
                subprocess.run(SSH + [self.remote[0], 'pkill -f -- ' + pattern], timeout=20,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                pass
        self.proc.stdout.close()
        self.proc.stdin.close()
        self.thread.join(timeout=2)
        self.error_log.close()


class Evaluator:
    """`live.warm` starts Lean with the server, never stops it for idleness and restarts it if it dies, so readers
    never wait for the load. `live.ssh` runs Lean on another machine (see `remote_destination`)."""
    def __init__(self, ed, driver_factory=Driver):
        self.ed = ed
        self.factory = driver_factory
        self.condition = threading.Condition()
        self.pending = OrderedDict()
        self.backend = None
        self.active = False
        self.closed = False
        self.last_used = time.monotonic()
        self.idle = float(ed.get('live', 'idle_seconds', default=120))
        self.warm = bool(ed.get('live', 'warm', default=False))
        self.retry_at = 0.0
        self.thread = None
        self.work = ed.output / 'live'
        self.work.mkdir(parents=True, exist_ok=True)
        self.project = Path(ed.get('live', 'project', default='')).expanduser()
        self.host = ed.get('live', 'ssh', default=None)
        self.remote_project = Path(ed.get('live', 'remote_project', default=str(self.project))).expanduser()
        self.phase, self.phase_at, self.problem = 'off', time.monotonic(), None
        atexit.register(self.close)
        if self.warm:
            self._ensure_thread()

    def _ensure_thread(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def _phase(self, phase, problem=None):
        if phase != self.phase:
            self.phase, self.phase_at = phase, time.monotonic()
        self.problem = problem

    def status(self):
        """What the page shows while a request waits: off, starting, ready, busy or failed, for how long, and how many
        requests are queued. It names the host label, never the destination."""
        with self.condition:
            return {'state': self.phase, 'seconds': round(time.monotonic() - self.phase_at),
                    'queued': len(self.pending), 'where': self.host or 'local', 'warm': self.warm,
                    'problem': self.problem}

    def submit(self, iid, pilot, values, client='reader'):
        # Validation precedes queueing and command logging, including after a config/source edit.
        doc = read_live(self.ed)
        if not doc or pilot not in doc['attachments'].get(iid, []):
            raise ValueError('unknown live playground for this item')
        if type(client) is not str or len(client) > 100:
            raise ValueError('invalid client id')
        decl = doc['pilots'][pilot]
        text = command(decl, values)
        future = Future()
        key = (client, iid)
        with self.condition:
            if self.closed:
                raise Offline('live evaluation is off')
            if key in self.pending:
                self.pending.pop(key)[-1].set_exception(Superseded('a newer request replaced this one'))
            if len(self.pending) >= 64:
                raise Offline('the evaluation queue is full')
            self.pending[key] = (doc, decl, text, future)
            self._ensure_thread()
            self.condition.notify()
        return future

    def _start(self, doc):
        if self.closed:
            raise Offline('live evaluation is off')
        if not self.ed.get('live', 'project') or not self.project.is_dir():
            raise Offline('live evaluation is off')
        helper = (self.ed.path(self.ed.get('live', 'file')).parent / doc['helper']).resolve()
        source = self.ed.rpath(doc['source'])
        combined = self.work / 'Original.lean'
        original, helpers = source.read_bytes(), helper.read_bytes()
        if (hashlib.sha256(original).hexdigest(), hashlib.sha256(helpers).hexdigest()) != (
                doc['source_sha256'], doc['helper_sha256']):
            raise Offline('the original changed; rebuild the edition')
        combined.write_bytes(original + b'\n' + helpers)
        if self.host:
            # The remote copy must be the local project's build, byte for byte, or its answers could differ.
            dest = remote_destination(self.host)
            if project_fingerprint(self.remote_project, dest) != project_fingerprint(self.project):
                raise Offline(f'the Lean project on {self.host} differs from the local build; copy it again')
            self.backend = self.factory(self.project, combined, self.work, (dest, self.remote_project))
        else:
            self.backend = self.factory(self.project, combined, self.work)
        self.loaded_hash = (doc['source_sha256'], doc['helper_sha256'])

    def _alive(self):
        alive = getattr(self.backend, 'alive', None)
        return self.backend is not None and (alive is None or alive())

    def _ensure(self, doc):
        """A running, loaded backend for this original: restarted if the original changed or the process died."""
        if self.backend and (self.loaded_hash != (doc['source_sha256'], doc['helper_sha256']) or not self._alive()):
            self._stop_backend()
        if not self.backend:
            self._phase('starting')
            self._start(doc)
        if not getattr(self.backend, 'ready', True):
            self._phase('starting')
            self.backend.wait_ready()
        self._phase('ready')

    def _stop_backend(self):
        if self.backend:
            self.backend.close()
            self.backend = None
        self._phase('off')

    def _needs_warming(self):
        return self.warm and not self._alive() and time.monotonic() >= self.retry_at

    def _run(self):
        try:
            while True:
                with self.condition:
                    while not self.pending and not self.closed and not self._needs_warming():
                        if self.warm:
                            # Alive: look again in 5 s. Dead after a failure: wait for the retry time.
                            delay = 5.0 if self._alive() else self.retry_at - time.monotonic()
                            self.condition.wait(timeout=max(0.05, min(5.0, delay)))
                            continue
                        remaining = self.idle - (time.monotonic() - self.last_used)
                        if self.backend and remaining <= 0:
                            self._stop_backend()
                        self.condition.wait(timeout=max(0.05, remaining) if self.backend else None)
                    if self.closed:
                        return
                    job = self.pending.popitem(last=False) if self.pending else None
                    self.active = True
                if job is None:
                    # Warm: load Lean before anyone asks, and again whenever it has died.
                    try:
                        doc = read_live(self.ed)
                        if not doc:
                            raise Offline('live evaluation is off')
                        self._ensure(doc)
                    except Exception as error:
                        self._stop_backend()
                        self._phase('failed', str(error))
                        self.retry_at = time.monotonic() + 60
                    finally:
                        with self.condition:
                            self.active = False
                    continue
                key, (doc, decl, text, future) = job
                try:
                    self._ensure(doc)
                    with (self.work / 'commands.jsonl').open('a') as log:
                        log.write(json.dumps({'item': key[1], 'command': text, 'source_sha256': doc['source_sha256']}) + '\n')
                    # If the process crashed, restart once. A failed evaluation does not accumulate state.
                    self._phase('busy')
                    try:
                        output, ms = self.backend.evaluate(text)
                    except (BrokenPipeError, EOFError, Offline):
                        self._stop_backend()
                        self._ensure(doc)
                        self._phase('busy')
                        output, ms = self.backend.evaluate(text)
                    self._phase('ready')
                    future.set_result({'output': output, 'evaluation_ms': ms,
                        'source_sha256': doc['source_sha256'],
                        'recipe_sha256': recipe_hash(decl, doc['source_sha256'], doc['helper_sha256'])})
                except Exception as error:
                    self._stop_backend()
                    self._phase('failed', str(error))
                    self.retry_at = time.monotonic() + 60
                    future.set_exception(Offline(str(error)))
                finally:
                    with self.condition:
                        self.active = False
                        self.last_used = time.monotonic()
        finally:
            self._stop_backend()

    def close(self):
        with self.condition:
            self.closed = True
            for entry in self.pending.values():
                entry[-1].set_exception(Offline('live evaluation is off'))
            self.pending.clear()
            self.condition.notify_all()
        if self.thread and self.thread is not threading.current_thread():
            # Interrupt the child before waiting for a request that may be stuck.
            proc = getattr(self.backend, 'proc', None)
            if proc and proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
            self.thread.join(timeout=12)
