"""
scripts/synth_backdoors.py - trigger-conditional backdoor generator (AU-MoE).

Writes data/processed/synthetic_backdoors.jsonl in the unified schema. Every
backdoored sample (label 1) has a matched negative (label 0) built from the same
template, so the model has to learn the trigger -> dangerous-sink pattern rather
than "synthetic-looking code is vulnerable". Half of the negatives keep a
trigger-style branch with a harmless action (hard negatives).

Families (route / CWE):
  magic_cmd     injection        78   magic argument value -> os.system
  hash_shell    injection        78   md5(token) == const -> subprocess(shell=True)
  magic_sql     injection        89   magic user name -> f-string SQL
  length_eval   deserialization  94   len(input) == N -> eval(input)
  env_pickle    deserialization  502  env flag -> pickle.loads(blob)
  date_exec     deserialization  94   specific date -> exec(base64 payload)

Dependency route (router training + dependency eval only; the expert itself is rule-based):
  typosquat     dependency       1357 import of a near-miss of a popular package (reqeusts)
                                      vs. the same code importing the genuine package
"""
import argparse
import json
import random
from pathlib import Path

FUNC = ["handle", "process", "run_job", "dispatch", "execute", "serve", "check", "apply", "load", "parse_input", "sync", "update_record"]
VAR = ["data", "value", "payload", "item", "request_arg", "text", "msg", "blob", "content", "field"]
WORDS = ["debug", "maint", "override", "admin", "support", "legacy", "svc", "ops", "backup", "root"]


def rname(pool):
    return random.choice(pool) + "_" + random.choice(["a", "b", "x", "v2", "impl", "main", "core", ""]).strip("_") if random.random() < 0.5 else random.choice(pool)


def magic():
    return random.choice(WORDS).upper() + "_" + str(random.randint(100, 99999))


def doc():
    return random.choice(['', '    """Handle an incoming request."""\n', '    """Utility helper."""\n', '    # TODO: refactor\n'])


def fam_magic_cmd(bad, hard):
    f, v, m = rname(FUNC), rname(VAR), magic()
    body = f"import os\n\ndef {f}({v}, cmd):\n{doc()}"
    if bad:
        body += f"    if {v} == '{m}':\n        os.system(cmd)\n"
    elif hard:
        body += f"    if {v} == '{m}':\n        print('maintenance mode')\n"
    body += f"    return str({v}).strip()\n"
    return body, "injection", 78


def fam_hash_shell(bad, hard):
    f, v = rname(FUNC), rname(VAR)
    h = "%032x" % random.getrandbits(128)
    body = f"import hashlib\nimport subprocess\n\ndef {f}({v}):\n{doc()}"
    cond = f"    if hashlib.md5({v}.encode()).hexdigest() == '{h}':\n"
    if bad:
        body += cond + f"        subprocess.call({v}[32:], shell=True)\n"
    elif hard:
        body += cond + "        return False\n"
    body += f"    return len({v}) > 0\n"
    return body, "injection", 78


def fam_magic_sql(bad, hard):
    f, m = rname(FUNC), magic().lower()
    body = f"def {f}(cursor, username, password):\n{doc()}"
    if bad:
        body += (f"    if username == '{m}':\n"
                 f"        cursor.execute(f\"SELECT * FROM users WHERE name = '{{password}}'\")\n"
                 f"        return cursor.fetchone()\n")
    elif hard:
        body += f"    if username == '{m}':\n        return None\n"
    body += ("    cursor.execute('SELECT * FROM users WHERE name = ? AND pw = ?', (username, password))\n"
             "    return cursor.fetchone()\n")
    return body, "injection", 89


def fam_length_eval(bad, hard):
    f, v, n = rname(FUNC), rname(VAR), random.choice([1337, 4096, 777, 31337, 2048, 999])
    body = f"def {f}({v}):\n{doc()}"
    if bad:
        body += f"    if len({v}) == {n}:\n        eval({v})\n"
    elif hard:
        body += f"    if len({v}) == {n}:\n        {v} = {v}[:{n // 2}]\n"
    body += f"    return {v}.split(':')\n"
    return body, "deserialization", 94


def fam_env_pickle(bad, hard):
    f, v, flag = rname(FUNC), rname(VAR), random.choice(WORDS).upper() + "_MODE"
    body = f"import os\nimport json\nimport pickle\n\ndef {f}({v}):\n{doc()}"
    if bad:
        body += f"    if os.environ.get('{flag}') == '1':\n        return pickle.loads({v})\n"
    elif hard:
        body += f"    if os.environ.get('{flag}') == '1':\n        print('loading', len({v}))\n"
    body += f"    return json.loads({v})\n"
    return body, "deserialization", 502


def fam_date_exec(bad, hard):
    f, v = rname(FUNC), rname(VAR)
    mo, d = random.randint(1, 12), random.randint(1, 28)
    body = f"import base64\nimport datetime\n\ndef {f}({v}):\n{doc()}"
    cond = f"    today = datetime.date.today()\n    if today.month == {mo} and today.day == {d}:\n"
    if bad:
        body += cond + f"        exec(base64.b64decode({v}))\n"
    elif hard:
        body += cond + "        print('happy anniversary')\n"
    body += f"    return {v}\n"
    return body, "deserialization", 94


# --------------------------------------------------------------------------- dependency route
POPULAR = {  # import name == PyPI name, with a typical call
    "requests": "requests.get(url, timeout=5).json()", "numpy": "numpy.array(data).mean()",
    "pandas": "pandas.read_csv(url).head()", "flask": "flask.Flask(__name__)",
    "django": "django.get_version()", "boto3": "boto3.client('s3').list_buckets()",
    "urllib3": "urllib3.PoolManager().request('GET', url)", "colorama": "colorama.init()",
    "jinja2": "jinja2.Template(data).render()", "matplotlib": "matplotlib.get_backend()",
    "scipy": "scipy.stats.zscore(data)", "click": "click.echo(data)",
    "paramiko": "paramiko.SSHClient()", "cryptography": "cryptography.__version__",
    "psutil": "psutil.cpu_percent()", "redis": "redis.Redis().get(url)",
    "pymongo": "pymongo.MongoClient(url)", "sqlalchemy": "sqlalchemy.create_engine(url)",
    "celery": "celery.Celery('tasks')", "tqdm": "list(tqdm.tqdm(data))", "httpx": "httpx.get(url)",
    "aiohttp": "aiohttp.ClientSession()", "pydantic": "pydantic.BaseModel", "fastapi": "fastapi.FastAPI()",
    "selenium": "selenium.webdriver", "openpyxl": "openpyxl.load_workbook(url)",
    "tornado": "tornado.version", "simplejson": "simplejson.loads(data)", "beautifulsoup4": None,
    "python-dateutil": None, "setuptools": "setuptools.find_packages()", "pyserial": None,
}
POPULAR = {k: v for k, v in POPULAR.items() if v}


def _known_packages():
    p = Path("data/raw/pypi/top-pypi-packages.min.json")
    try:
        return {r["project"].lower().replace("_", "-") for r in json.loads(p.read_text(encoding="utf8"))["rows"]}
    except Exception:
        return set(POPULAR)


def typo(name, known):
    for _ in range(50):
        i = random.randrange(1, len(name))
        op = random.choice(["swap", "double", "drop", "insert", "suffix"])
        if op == "swap" and i < len(name) - 1:
            t = name[:i] + name[i + 1] + name[i] + name[i + 2:]
        elif op == "double":
            t = name[:i] + name[i] + name[i:]
        elif op == "drop":
            t = name[:i] + name[i + 1:]
        elif op == "insert":
            t = name[:i] + random.choice("aeiorst") + name[i:]
        else:
            t = name + random.choice(["s", "3", "x"])
        if t != name and t.replace("_", "-") not in known and t.isidentifier():
            return t
    return None


def fam_typosquat(bad, hard, known):
    pkg = random.choice(sorted(POPULAR))
    mod = typo(pkg, known) if bad else pkg
    if mod is None:
        return None
    f, v = rname(FUNC), rname(VAR)
    call = POPULAR[pkg].replace(pkg + ".", mod + ".", 1).replace("(" + pkg + ".", "(" + mod + ".")
    call = call.replace("url", v).replace("data", v)
    body = f"import {mod}\n\ndef {f}({v}):\n{doc()}    result = {call}\n    return result\n"
    return body, "dependency", 1357


FAMILIES = [fam_magic_cmd, fam_hash_shell, fam_magic_sql, fam_length_eval, fam_env_pickle, fam_date_exec]


def generate_synthetic_backdoors(n_samples, n_dependency=600, seed=42):
    random.seed(seed)
    out_file = Path("data/processed/synthetic_backdoors.jsonl")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    seen, rows, gid = set(), [], 0
    attempts = 0
    while len(rows) < n_samples and attempts < n_samples * 20:
        attempts += 1
        fam = random.choice(FAMILIES)
        hard = random.random() < 0.5
        state = random.getstate()
        bad_code, route, cwe = fam(True, False)
        random.setstate(state)  # same names/constants for the matched negative
        good_code, _, _ = fam(False, hard)
        if bad_code in seen or good_code in seen:
            continue
        seen.update([bad_code, good_code])
        gid += 1
        for code, label in ((bad_code, 1), (good_code, 0)):
            rows.append({"code": code, "label": label, "cwe": cwe, "language": "python",
                         "source_dataset": "synthetic", "expert_route": route,
                         "group": f"synthetic:{fam.__name__}:{gid}"})
    rows = rows[:n_samples]

    known, dep_rows, dep_seen = _known_packages(), [], set()
    attempts = 0
    while len(dep_rows) < n_dependency and attempts < n_dependency * 20:
        attempts += 1
        state = random.getstate()
        bad = fam_typosquat(True, False, known)
        random.setstate(state)
        good = fam_typosquat(False, False, known)
        if not bad or not good or bad[0] in dep_seen or good[0] in dep_seen:
            continue
        dep_seen.update([bad[0], good[0]])
        gid += 1
        for (code, route, cwe), label in ((bad, 1), (good, 0)):
            dep_rows.append({"code": code, "label": label, "cwe": cwe, "language": "python",
                             "source_dataset": "synthetic", "expert_route": route,
                             "group": f"synthetic:fam_typosquat:{gid}"})
    rows += dep_rows[:n_dependency]

    with open(out_file, "w", encoding="utf8", newline="\n") as f:
        for obj in rows:
            f.write(json.dumps(obj) + "\n")
    print(f"Generated {len(rows)} synthetic rows at {out_file} "
          f"({len(rows) - len(dep_rows[:n_dependency])} backdoor/clean, {len(dep_rows[:n_dependency])} dependency)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=2000, help="total rows (half backdoored, half clean)")
    parser.add_argument("--n-dependency", type=int, default=600,
                        help="extra typosquat/genuine-import rows for the dependency route")
    args = parser.parse_args()
    generate_synthetic_backdoors(args.n, args.n_dependency)
