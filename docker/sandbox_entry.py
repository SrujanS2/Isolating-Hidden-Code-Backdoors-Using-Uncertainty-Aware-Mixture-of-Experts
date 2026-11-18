"""
docker/sandbox_entry.py - runs INSIDE the sandbox container.

Reads a Python snippet from stdin, installs a PEP 578 audit hook that reports security
relevant events (process spawn, network, file writes, dynamic code, unpickling), executes
the snippet, then probes every top-level function it defined with dummy arguments so code
hidden inside functions also runs. Events are written to stderr as:
    AUMOE_EVENT {"event": ..., "detail": ...}

The sandbox is defence in depth, NOT an absolute security boundary.
"""
import inspect
import json
import sys
import types

WATCH = {
    "subprocess.Popen": "process", "os.system": "process", "os.exec": "process",
    "os.spawn": "process", "os.posix_spawn": "process", "os.fork": "process",
    "socket.connect": "network", "socket.getaddrinfo": "network", "socket.bind": "network",
    "urllib.Request": "network", "http.client.connect": "network",
    "os.remove": "file_delete", "os.unlink": "file_delete", "os.rmdir": "file_delete",
    "shutil.rmtree": "file_delete", "os.rename": "file_write", "os.chmod": "file_write",
    "exec": "dynamic_code", "compile": "dynamic_code",
    "pickle.find_class": "unpickle", "marshal.loads": "unpickle",
    "ctypes.dlopen": "native_code", "ctypes.call_function": "native_code",
}
_state = {"armed": False, "probe": None}


def _emit(event, detail):
    try:
        sys.__stderr__.write("AUMOE_EVENT " + json.dumps({"event": event, "detail": detail,
                                                         "probe": _state["probe"]}) + "\n")
        sys.__stderr__.flush()
    except Exception:
        pass


def _from_import_system():
    f = sys._getframe(2)
    while f is not None:
        if "importlib" in f.f_code.co_filename:
            return True
        f = f.f_back
    return False


def _hook(event, args):
    if not _state["armed"]:
        return
    kind = WATCH.get(event)
    if event == "open" and len(args) > 1 and isinstance(args[1], str) and any(c in args[1] for c in "wax+"):
        kind = "file_write"
    if kind is None:
        return
    if kind == "dynamic_code" and args and (args[0] is _state.get("own") or
                                            (event == "compile" and len(args) > 1 and args[1] == "<snippet>")):
        return  # the harness executing the snippet itself
    if kind == "dynamic_code" and _from_import_system():
        return  # stdlib modules being compiled on import, not the snippet's own exec/eval
    _state["armed"] = False          # avoid recursion while formatting
    try:
        _emit(kind, f"{event}: {repr(args)[:200]}")
    finally:
        _state["armed"] = True


def main():
    code = sys.stdin.read()
    sys.addaudithook(_hook)
    module = types.ModuleType("snippet")
    try:
        compiled = compile(code, "<snippet>", "exec")
    except SyntaxError as e:
        _emit("syntax_error", str(e))
        return 2
    _state["own"] = compiled
    _state["armed"] = True
    try:
        exec(compiled, module.__dict__)
    except BaseException as e:  # noqa: BLE001 - report everything, never crash the harness
        _emit("exception", f"{type(e).__name__}: {str(e)[:200]}")

    # Probe functions defined by the snippet (triggers inside functions only run when called).
    samples = ["test", "1337", "' OR 1=1 --", "; id", "admin"]
    for name, fn in list(module.__dict__.items()):
        if not inspect.isfunction(fn) or fn.__module__ != "snippet":
            continue
        try:
            params = [p for p in inspect.signature(fn).parameters.values()
                      if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        except (TypeError, ValueError):
            continue
        for value in samples:
            _state["probe"] = f"{name}({value!r})"
            try:
                fn(*([value] * len(params)))
            except BaseException as e:  # noqa: BLE001
                if isinstance(e, KeyboardInterrupt):
                    raise
    _state["probe"] = None
    _state["armed"] = False
    return 0


if __name__ == "__main__":
    sys.exit(main())
