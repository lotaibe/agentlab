from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTLAB = ROOT / ".venv/bin/agentlab"
PORT = 8000
SERVED_MODEL = "agent"


def variant_model(spec: dict, variant: dict) -> tuple[str, str]:
    return variant.get("model", spec["model"]), variant.get("revision", spec["revision"])


def mount_path(model_id: str) -> str:
    return "/models/" + model_id.replace("/", "--")


def log(msg: str) -> None:
    print(f"[runner] {time.strftime('%H:%M:%S')} {msg}", flush=True)


def wait_healthy(proc: subprocess.Popen, timeout_s: float) -> None:
    end = time.time() + timeout_s
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"engine exited with {proc.returncode}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=5) as r:
                if r.status == 200:
                    return
        except OSError:
            pass
        time.sleep(5)
    raise TimeoutError("engine did not become healthy")


def run_variant(spec: dict, variant: dict, db: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    model_path = mount_path(variant_model(spec, variant)[0])
    cmd = [
        "vllm",
        "serve",
        model_path,
        "--served-model-name",
        SERVED_MODEL,
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        *shlex.split(spec["vllm_args"]),
        *shlex.split(variant["vllm_args"]),
    ]
    log(f"{variant['name']}: {shlex.join(cmd)}")
    with (out / "vllm.log").open("w") as engine_log:
        proc = subprocess.Popen(cmd, stdout=engine_log, stderr=subprocess.STDOUT)
        try:
            started = time.time()
            wait_healthy(proc, 1500)
            log(f"{variant['name']}: engine healthy after {time.time() - started:.0f}s")
            check = subprocess.run(
                [
                    str(AGENTLAB),
                    "check",
                    "--db",
                    str(db),
                    "--base-url",
                    f"http://127.0.0.1:{PORT}/v1",
                    "--model",
                    SERVED_MODEL,
                    "--count",
                    str(spec["scenarios"]),
                    "--max-llm-calls",
                    str(spec["max_llm_calls"]),
                    "--out",
                    str(out / "check.jsonl"),
                    *shlex.split(variant.get("check_args", "")),
                ],
                capture_output=True,
                text=True,
            )
            (out / "check.stderr").write_text(check.stderr)
            print(check.stdout, flush=True)
            if check.returncode != 0:
                log(f"{variant['name']}: check failed\n{check.stderr[-4000:]}")
                return {"variant": variant["name"], "error": check.stderr[-2000:]}
            return {"variant": variant["name"], **json.loads(check.stdout)}
        finally:
            proc.terminate()
            try:
                proc.wait(60)
            except subprocess.TimeoutExpired:
                proc.kill()


def upload(repo: str, run_id: str, out: Path) -> None:
    from huggingface_hub import HfApi

    log(f"uploading {out} to {repo}:runs/{run_id}")
    HfApi().upload_folder(
        repo_id=repo,
        repo_type="dataset",
        folder_path=str(out),
        path_in_repo=f"runs/{run_id}",
        commit_message=f"results {run_id}",
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--upload-repo")
    ap.add_argument("--run-id", required=True)
    a = ap.parse_args()

    spec = tomllib.loads((ROOT / a.spec).read_text())
    out = Path(a.out)
    db = out / "scenarios.db"
    subprocess.run([str(AGENTLAB), "generate", "--count", "50", "--seed", "7", "--db", str(db)], check=True)

    summaries = []
    try:
        for variant in spec["variants"]:
            try:
                summaries.append(run_variant(spec, variant, db, out / variant["name"]))
            except Exception as e:  # noqa: BLE001
                log(f"{variant['name']}: {e!r}")
                summaries.append({"variant": variant["name"], "error": repr(e)})
        (out / "summary.json").write_text(json.dumps(summaries, indent=2))
        print(json.dumps(summaries, indent=2), flush=True)
    finally:
        db.unlink(missing_ok=True)
        if a.upload_repo:
            upload(a.upload_repo, a.run_id, out)
    if any("error" in s for s in summaries):
        sys.exit(1)


if __name__ == "__main__":
    main()
