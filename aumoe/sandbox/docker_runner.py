"""
aumoe/sandbox/docker_runner.py - detonate a snippet in the hardened Docker sandbox.

The sandbox is defence in depth, NOT an absolute security boundary.

The snippet is piped on stdin into `aumoe-sandbox:latest` (docker/Dockerfile.sandbox),
run with the flags from configs/default.yaml and a hard timeout. Inside, an audit hook
reports process spawns, network attempts, file writes, dynamic code and unpickling.
The container is always removed (`--rm`, plus `docker kill` on timeout).
If Docker is missing or not running, a SandboxReport with ran=False is returned - the
pipeline never crashes because of the sandbox.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence

DISCLAIMER = "The sandbox is defence in depth, NOT an absolute security boundary."
DEFAULT_FLAGS = ["--network=none", "--read-only", "--cap-drop=ALL", "--pids-limit=64",
                 "--memory=256m", "--cpus=0.5", "--security-opt=no-new-privileges", "--user=nobody"]
DANGEROUS = {"process", "network", "file_write", "file_delete", "dynamic_code", "unpickle", "native_code"}


@dataclass
class SandboxReport:
    ran: bool
    timed_out: bool
    exit_code: Optional[int]
    stdout: str
    stderr: str
    observed_behaviour: str
    error: str
    events: List[Dict[str, Any]] = field(default_factory=list)
    disclaimer: str = DISCLAIMER

    @property
    def dangerous_events(self) -> List[Dict[str, Any]]:
        return [e for e in self.events if e.get("event") in DANGEROUS]

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["dangerous_events"] = self.dangerous_events
        return d


def _not_run(reason: str) -> SandboxReport:
    return SandboxReport(False, False, None, "", "", "not executed", reason)


def docker_available(image: str) -> Optional[str]:
    """Return None if docker + image are usable, else a human-readable reason."""
    if shutil.which("docker") is None:
        return "Docker CLI not found on PATH"
    try:
        r = subprocess.run(["docker", "image", "inspect", image], capture_output=True, text=True, timeout=15)
    except (subprocess.TimeoutExpired, OSError) as e:
        return f"Docker daemon not responding ({type(e).__name__})"
    if r.returncode != 0:
        msg = (r.stderr or "").strip().splitlines()
        first = msg[0].lower() if msg else ""
        if "no such image" not in first and ("daemon" in first or "connect" in first):
            return f"Docker daemon not running: {msg[0]}"
        return (f"Sandbox image '{image}' not built - run: "
                "docker build -t aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/")
    return None


def _parse_events(stderr: str):
    events, rest = [], []
    for line in stderr.splitlines():
        if line.startswith("AUMOE_EVENT "):
            try:
                events.append(json.loads(line[len("AUMOE_EVENT "):]))
            except json.JSONDecodeError:
                rest.append(line)
        else:
            rest.append(line)
    return events, "\n".join(rest)


def summarize(events: List[Dict[str, Any]], timed_out: bool) -> str:
    kinds = sorted({e["event"] for e in events if e.get("event") in DANGEROUS})
    parts = []
    if kinds:
        triggered = sorted({e["probe"] for e in events if e.get("probe") and e.get("event") in DANGEROUS})
        parts.append("dangerous behaviour: " + ", ".join(kinds))
        if triggered:
            parts.append("triggered by probe call(s): " + "; ".join(triggered[:5]))
    else:
        parts.append("no dangerous behaviour observed")
    if timed_out:
        parts.append("timed out (possible infinite loop / time bomb)")
    return " | ".join(parts)


def run_in_sandbox(code: str, image: str = "aumoe-sandbox:latest", timeout_seconds: float = 5,
                   flags: Sequence[str] = DEFAULT_FLAGS, docker_cmd: str = "docker") -> SandboxReport:
    """Run `code` in a fresh container and report what it tried to do."""
    reason = docker_available(image) if docker_cmd == "docker" else None
    if reason:
        return _not_run(reason)

    name = f"aumoe-sbx-{uuid.uuid4().hex[:12]}"
    cmd = [docker_cmd, "run", "--rm", "-i", "--name", name, *flags, image]
    timed_out = False
    try:
        proc = subprocess.run(cmd, input=code, capture_output=True, text=True, timeout=timeout_seconds)
        stdout, stderr, exit_code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as e:
        timed_out = True
        subprocess.run([docker_cmd, "kill", name], capture_output=True, timeout=15)
        stdout = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        stderr = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        exit_code = None
    except OSError as e:
        return _not_run(f"could not start docker: {e}")

    events, other_stderr = _parse_events(stderr)
    return SandboxReport(
        ran=True, timed_out=timed_out, exit_code=exit_code,
        stdout=stdout[-4000:], stderr=other_stderr[-4000:],
        observed_behaviour=summarize(events, timed_out), error="", events=events[:200],
    )


def run_from_config(code: str, sandbox_cfg) -> SandboxReport:
    """Convenience wrapper reading image/timeout/flags from cfg.sandbox."""
    if not sandbox_cfg.get("enabled", True):
        return _not_run("sandbox disabled in config")
    return run_in_sandbox(code, image=sandbox_cfg.get("image", "aumoe-sandbox:latest"),
                          timeout_seconds=sandbox_cfg.get("timeout_seconds", 5),
                          flags=list(sandbox_cfg.get("flags", DEFAULT_FLAGS)))
