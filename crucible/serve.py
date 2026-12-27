"""Serves a small open model on this laptop with Ollama, so it can do the AI grader's job without the internet.

Crucible starts its own Ollama server on its own port, with settings chosen for an 8 GB graphics card, and stops it
afterwards. The Ollama app you may have open isn't touched. Models are shared with it, so nothing downloads twice.
"""
import json
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import requests

from crucible import judge
from crucible.config import RESULTS
from crucible.rubric import KINDS

SCHEMA = {"type": "object", "required": ["reason", "verdict", "kind"],
          "properties": {"reason": {"type": "string"}, "verdict": {"type": "string", "enum": ["right", "wrong"]},
                         "kind": {"type": "string", "enum": ["none", *KINDS]}}}
HOT, COOL = 83, 72  # graphics card, in °C: pause above the first, carry on below the second


class ServeError(Exception):
    """A problem worth showing in plain words."""


def find_ollama():
    installed = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    found = shutil.which("ollama") or (str(installed) if installed.exists() else None)
    if not found:
        raise ServeError("Can't find Ollama. Install it from ollama.com, then run this again.")
    return found


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """with Server(parallel=1, context=8192) as server: ..."""

    def __init__(self, parallel=1, context=8192):
        self.parallel, self.context, self.program = parallel, context, find_ollama()
        self.address = f"127.0.0.1:{free_port()}"
        self.url = f"http://{self.address}"
        self.env = {**os.environ, "OLLAMA_HOST": self.address, "OLLAMA_NUM_PARALLEL": str(parallel),
                    "OLLAMA_CONTEXT_LENGTH": str(context), "OLLAMA_MAX_LOADED_MODELS": "1",
                    # 8-bit working memory: half the size, so the model and its context fit on the card together
                    "OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0"}
        self.loaded = None

    def __enter__(self):
        RESULTS.mkdir(exist_ok=True)
        self.log = open(RESULTS / "ollama.log", "w", encoding="utf-8")
        self.process = subprocess.Popen([self.program, "serve"], env=self.env, stdout=self.log, stderr=self.log)
        for _ in range(60):
            if self.process.poll() is not None:
                break
            try:
                self.version = requests.get(self.url + "/api/version", timeout=2).json()["version"]
                return self
            except requests.RequestException:
                time.sleep(0.5)
        self.__exit__()
        raise ServeError("Ollama didn't start. Send Claude results\\ollama.log.")

    def __exit__(self, *_):
        try:
            if self.loaded and self.process.poll() is None:  # frees the card's memory before stopping
                requests.post(self.url + "/api/generate", json={"model": self.loaded, "keep_alive": 0}, timeout=20)
        except requests.RequestException:
            pass
        if self.process.poll() is None:
            if os.name == "nt":  # /T also stops the process that holds the model
                subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"], capture_output=True)
            else:
                self.process.terminate()
            self.process.wait(20)
        self.log.close()

    def models(self):
        return {m["name"] for m in requests.get(self.url + "/api/tags", timeout=10).json()["models"]}

    def load(self, model):
        """Downloads the model if it's missing, loads it, and returns the share of it on the graphics card (0 to 1)."""
        if model not in self.models():
            print(f"   Downloading {model} (only this once)...", flush=True)
            if subprocess.run([self.program, "pull", model], env=self.env).returncode:
                raise ServeError(f"Couldn't download {model}. Check the internet and run this again; it carries on.")
        self.loaded = model
        self._post({"model": model, "messages": [], "options": {"num_ctx": self.context}}, 300)
        for m in requests.get(self.url + "/api/ps", timeout=10).json()["models"]:
            if m["name"] == model:
                return m.get("size_vram", 0) / m["size"]
        return 0.0

    def _post(self, body, timeout):
        try:
            reply = requests.post(self.url + "/api/chat", json={**body, "stream": False, "keep_alive": "10m"}, timeout=timeout)
        except requests.RequestException as problem:
            raise ServeError(f"Ollama stopped answering ({type(problem).__name__}). Send Claude results\\ollama.log.")
        if reply.status_code != 200:
            raise ServeError(f"Ollama answered with an error: {reply.text[:200]}")
        return reply.json()

    def grade(self, case, model):
        """The same rules, prompt and answer format as the Gemini grader (crucible/judge.py)."""
        started = time.time()
        r = self._post({"model": model, "think": False, "format": SCHEMA, "truncate": False,
                        "messages": [{"role": "system", "content": judge.SYSTEM},
                                     {"role": "user", "content": judge.build_prompt(case)}],
                        "options": {"temperature": 0, "seed": 1, "num_ctx": self.context, "num_predict": 600}}, 180)
        try:
            v = json.loads(r["message"]["content"])
            v = {k: v[k] for k in ("reason", "verdict", "kind")}
        except (ValueError, KeyError, TypeError):  # counted openly in the report instead of being retried until it works
            v = {"reason": "The model's reply was cut off or unreadable.", "verdict": "none", "kind": "none"}
        return {**v, "prompt": judge.fingerprint(case), "seconds": round(time.time() - started, 2),
                "tokens_in": r.get("prompt_eval_count", 0), "tokens_out": r.get("eval_count", 0),
                "speed": round(r.get("eval_count", 0) / max(r.get("eval_duration", 0) / 1e9, 1e-9), 1)}


class Card:
    """Reads the graphics card's temperature and power once a second."""

    def __init__(self):
        self.readings, self.stop = [], threading.Event()
        self.program = shutil.which("nvidia-smi")
        if self.program:
            threading.Thread(target=self._watch, daemon=True).start()

    def _read(self):
        try:
            text = subprocess.run([self.program, "--query-gpu=temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=10).stdout
            heat, watts = text.splitlines()[0].split(",")
            return time.time(), float(heat), float(watts)
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            return None

    def _watch(self):
        while not self.stop.wait(1):
            if r := self._read():
                self.readings.append(r)

    def since(self, start):
        """Average watts and highest temperature since a moment, or None for each if there was no reading."""
        recent = [r for r in self.readings if r[0] >= start] or self.readings[-1:]
        if not recent:
            return None, None
        return round(sum(r[2] for r in recent) / len(recent), 1), max(r[1] for r in recent)

    def rest(self):
        """Waits while the card is too hot. Called between answers, so it never counts as grading time."""
        if self.readings and self.readings[-1][1] >= HOT:
            print(f"      graphics card at {self.readings[-1][1]:.0f}°C, letting it cool...", flush=True)
            for _ in range(60):
                time.sleep(5)
                if self.readings[-1][1] <= COOL:
                    break
