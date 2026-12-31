#!/usr/bin/env python3
"""Knows the models: writes llama-swap's config, lists them, downloads them.

    models.py config OUT     models.py list     models.py download NAME

Reads $MODELS (folder), $PRESETS (models.json files, ":" between them; later ones win, null hides a model),
$LLAMA_SERVER, $CTX, $GPU_GB, $IDLE_SECONDS, $SCAN and $LLAMA_ARGS.
"""
import glob, hashlib, json, mmap, os, re, shlex, subprocess, sys, urllib.request

env = lambda name, default: os.environ.get(name) or default
MODELS = env("MODELS", "/models")


def presets():
    found = {}
    for path in env("PRESETS", "").split(":"):
        if path and os.path.exists(path):
            with open(path) as f:
                found.update(json.load(f))
    return {name: p for name, p in found.items() if p}


def paths(p):
    """Model files, draft and mmproj of a preset. Paths with a "/" are relative to the models folder."""
    full = lambda f: os.path.join(MODELS, f if "/" in f else os.path.join(p.get("dir", ""), f))
    return [full(f) for f in p["model"]], *(full(p[k]) if p.get(k) else None for k in ("draft", "mmproj"))


def has(p):
    model, *extra = paths(p)
    return all(os.path.exists(f) for f in [*model, *filter(None, extra)])


def is_chat_model(path):
    """Chat models carry a chat template near the start of the file; image models do not."""
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            return m[:4] == b"GGUF" and m.find(b"tokenizer.chat_template", 0, 64 << 20) >= 0
    except (OSError, ValueError):
        return False


def scanned(known):
    """Every other chat model in the folder, with default settings."""
    skip = {os.path.realpath(f) for p in known.values() for part in paths(p) if part
            for f in (part if isinstance(part, list) else [part])}
    found = {}
    for path in sorted(glob.glob(glob.escape(MODELS) + "/**/*.gguf", recursive=True)):
        name = os.path.basename(path)[:-5]
        shard = re.search(r"-(\d{5})-of-(\d{5})$", name)
        if os.path.realpath(path) in skip or re.search(r"(^|[-_.])(mmproj|mtp|dflash|draft)", name, re.I) \
                or (shard and shard[1] != "00001") or not is_chat_model(path):
            continue
        files = sorted(glob.glob(glob.escape(path[:-19]) + "-*-of-*.gguf")) if shard else [path]
        near = glob.glob(glob.escape(os.path.dirname(path)) + "/*mmproj*.gguf")
        found[name[:-15] if shard else name] = {
            "model": [os.path.abspath(f) for f in files], "mmproj": near[0] if len(near) == 1 else None, "args": "",
            "gpu_gb": round(sum(map(os.path.getsize, files + near[:1])) / 1e9 * 1.05 + 3)}
    return found


def available():
    known = presets()
    found = {name: p for name, p in known.items() if has(p)}
    return found if env("SCAN", "yes") == "no" else {**scanned(known), **found}


def read_int(path):
    try:
        with open(path) as f:
            return int(f.read())
    except (OSError, ValueError):
        return 0


def gpu_gb():
    """GB that models may use together, and whether there is a GPU at all."""
    with open("/proc/meminfo") as f:
        ram = int(f.readline().split()[1]) * 1024
    size, gpu = 0, bool(glob.glob("/dev/dri/renderD*"))
    for card in glob.glob("/sys/class/drm/card[0-9]*/device/mem_info_vram_total"):  # AMD
        vram = read_int(card)
        # Integrated graphics have little memory of their own and borrow the computer's.
        size = max(size, vram if vram > 2 << 30 else min(vram + read_int(card.replace("vram", "gtt")), ram * 0.6))
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20)
        size = max([size, *(int(x) << 20 for x in out.stdout.split() if x.isdigit())]) if out.returncode == 0 else size
        gpu = gpu or bool(size)
    except (OSError, subprocess.TimeoutExpired):
        pass
    size = size if gpu else 0
    # Intel graphics do not tell; their driver lets them use three quarters of the computer's memory.
    limit = int(float(env("GPU_GB", "0"))) or max(1, int((size or ram * 0.75) * 0.88 / 1e9))
    return limit, gpu, bool(size)


def cores():
    """Processor cores without counting hyperthreads. llama.cpp would skip the small cores of Intel laptops."""
    found = set()
    for path in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/topology/thread_siblings_list"):
        with open(path) as f:
            found.add(f.read())
    return min(len(found) or 4, len(os.sched_getaffinity(0)))


def intel():
    """Whether the graphics are Intel's. Vendor numbers: 0x8086 Intel, 0x1002 AMD, 0x10de NVIDIA."""
    found = set()
    for path in glob.glob("/sys/class/drm/card[0-9]*/device/vendor"):
        with open(path) as f:
            found.add(f.read().strip())
    return found == {"0x8086"}


def config(out):
    pool, gpu, known = gpu_gb()
    # Smaller steps on Intel graphics: they need less memory and cannot hit the driver's time limit.
    # Flash attention made an Iris Xe read prompts slower (260 instead of 360 tokens a second on an i5-1335U).
    common = ["-ub", env("UB", "2048" if known else "512"), "-fa", "off" if gpu and not known else "on"] + ([] if gpu else ["-t", str(cores())])
    # Intel's driver silently cancels work that is not finished 20 seconds after it was handed over, and the replies turn to
    # garbage. With patches/llama-intel-attention.patch, llama.cpp keeps few pieces of work unfinished at a time.
    waits = ["GGML_VK_DISABLE_ASYNC=1", "GGML_VK_MAX_IN_FLIGHT=" + env("MAX_IN_FLIGHT", "2")] if gpu and intel() else []
    ctx, models = env("CTX", "32768"), {}
    for name, p in available().items():
        model, draft, mmproj = paths(p)
        # gpu_gb is for 32K tokens of context; kv_kb is what each further token takes.
        need = round((p.get("gpu_gb") or pool) + max(0, int(ctx) - 32768) * p.get("kv_kb", 64) / 1e6)
        cmd = [env("LLAMA_SERVER", "llama-server"), "--alias", name, "-m", model[0]]
        cmd += ["-md", draft] if draft else []
        cmd += ["--mmproj", mmproj] if mmproj else []
        # Too big for the GPU: leave -ngl out, and llama.cpp puts what fits there and the rest in normal memory.
        cmd += ["-ngl", "99"] if gpu and need <= pool else []
        # The settings of the model come after the general ones, and those of the user last: the last one counts.
        cmd += ["--fit", "on", *common, "-c", ctx, *shlex.split(p.get("args", "")), *shlex.split(env("LLAMA_ARGS", ""))]
        models[name] = {"cmd": shlex.join(cmd) + " --host 127.0.0.1 --port ${PORT}",
                        "ttl": int(env("IDLE_SECONDS", "900")), "capacities": {"gpu_gb": min(need, pool)}, **({"env": waits} if waits else {})}
    with open(out, "w") as f:
        json.dump({"healthCheckTimeout": 600, "startPort": 11001, "captureBuffer": 0, "logToStdout": "proxy",
                   "sendLoadingState": True, "models": models,
                   "routing": {"router": {"use": "capacity", "settings": {"capacity": {"pools": {"gpu_gb": pool}}}}}}, f, indent=1)
    print(f"{len(models)} models, {pool} GB for models, {'GPU' if gpu else 'no GPU found'}: {', '.join(models) or 'none'}", flush=True)


def show():
    ready = available()
    for name, p in {**presets(), **ready}.items():
        print(f"{name:32} {str(p.get('gpu_gb', '?')) + ' GB':>7}  {'ready' if name in ready else 'not downloaded'}")


def download(name):
    p = presets().get(name) or sys.exit(f"unknown model: {name}")
    p.get("repo") or sys.exit(f"{name} has no download address")
    model, *extra = paths(p)
    for path in [*model, *filter(None, extra)]:
        file = os.path.basename(path)
        if os.path.exists(path):
            print(file, "is already there")
            continue
        # draft_repo and mmproj_repo name another place for that file.
        repo = p.get("draft_repo" if path == extra[0] else "mmproj_repo" if path == extra[1] else "repo") or p["repo"]
        url, part = f"https://huggingface.co/{repo}/resolve/main/{file}", path + ".part"
        os.makedirs(os.path.dirname(path), exist_ok=True)

        class Stay(urllib.request.HTTPRedirectHandler):  # the first answer carries the checksum
            def redirect_request(self, *args):
                return None
        try:
            head = urllib.request.build_opener(Stay).open(urllib.request.Request(url, method="HEAD"), timeout=60).headers
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 307, 308):
                sys.exit(f"{file}: {e}")
            head = e.headers
        want, total = (head.get("X-Linked-Etag") or "").strip('"'), int(head.get("X-Linked-Size") or 0)
        done = os.path.getsize(part) if os.path.exists(part) else 0
        digest = hashlib.sha256()
        with open(part, "ab+") as f:
            f.seek(0)
            while chunk := f.read(1 << 22):
                digest.update(chunk)
            if not total or done < total:
                request = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
                with urllib.request.urlopen(request, timeout=60) as r:
                    if done and r.status != 206:
                        sys.exit(f"{file}: cannot continue the download; delete {os.path.relpath(part, MODELS)} in the models folder and try again")
                    while chunk := r.read(1 << 22):
                        f.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        print(f"\r{file}  {done / 1e9:.1f} of {total / 1e9:.1f} GB", end="", flush=True)
        if len(want) != 64 or digest.hexdigest() != want:
            sys.exit(f"\n{file}: checksum does not match; delete {os.path.relpath(part, MODELS)} in the models folder and try again")
        os.rename(part, path)
        print(f"\r{file}  {done / 1e9:.1f} GB, checksum OK          ")


if __name__ == "__main__":
    command = {"config": config, "list": show, "download": download}.get(sys.argv[1] if len(sys.argv) > 1 else "")
    command(*sys.argv[2:]) if command else sys.exit(__doc__)
