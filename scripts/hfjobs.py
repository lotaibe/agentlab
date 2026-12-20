from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

from huggingface_hub import HfApi, Volume, get_token, snapshot_download
from job_runner import mount_path, variant_model

ROOT = Path(__file__).resolve().parents[1]
VLLM_IMAGE = "vllm/vllm-openai:v0.34.0"
UV_VERSION = "0.7.13"


def sh(*args: str) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def results_repo(api: HfApi) -> str:
    return f"{api.whoami()['name']}/agentlab-runs"


def seconds(timeout: str) -> int:
    units = {"s": 1, "m": 60, "h": 3600}
    return int(sum(float(n) * units[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)([smh])", timeout)))


def ensure_bundle(api: HfApi, repo: str, sha: str) -> str:
    path = f"bundles/{sha}.tar.gz"
    api.create_repo(repo, repo_type="dataset", private=True, exist_ok=True)
    if not api.file_exists(repo, path, repo_type="dataset"):
        data = subprocess.run(
            ["git", "archive", "--format=tar.gz", sha], cwd=ROOT, check=True, capture_output=True
        ).stdout
        print(f"uploading bundle {path} ({len(data) / 1e6:.1f} MB)")
        api.upload_file(
            path_or_fileobj=data,
            path_in_repo=path,
            repo_id=repo,
            repo_type="dataset",
            commit_message=f"bundle {sha[:8]}",
        )
    return path


def bootstrap(repo: str, bundle: str, spec: str, run_id: str) -> str:
    return f"""set -euo pipefail
echo "[bootstrap] $(date -u) host=$(hostname)"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
mkdir -p /work && cd /work
python3 - <<'PY'
import tarfile
from huggingface_hub import hf_hub_download
tarfile.open(hf_hub_download("{repo}", "{bundle}", repo_type="dataset")).extractall("/work")
PY
pip install -q uv=={UV_VERSION}
UV_PROJECT_ENVIRONMENT=/work/.venv uv sync -q --frozen --no-dev --python 3.12
python3 /work/scripts/job_runner.py --spec {spec} \\
  --out /work/results --upload-repo {repo} --run-id {run_id}
"""


def submit(a: argparse.Namespace) -> None:
    if sh("git", "status", "--porcelain"):
        sys.exit("refusing to submit: uncommitted changes (jobs run the committed tree)")
    sha = sh("git", "rev-parse", "HEAD")
    spec = tomllib.loads((ROOT / a.spec).read_text())
    name = Path(a.spec).parent.name
    run_id = f"{name}-{time.strftime('%Y%m%d-%H%M%S')}-{sha[:7]}"
    api = HfApi()
    repo = results_repo(api)
    script = bootstrap(repo, f"bundles/{sha}.tar.gz", a.spec, run_id)
    if a.dry_run:
        print(f"[dry-run] flavor={spec['flavor']} timeout={spec['timeout']} run_id={run_id} repo={repo}")
        print(script)
        return
    ensure_bundle(api, repo, sha)
    job = api.run_job(
        image=VLLM_IMAGE,
        command=["bash", "-c", script],
        secrets={"HF_TOKEN": get_token()},
        flavor=spec["flavor"],
        timeout=seconds(spec["timeout"]),
        volumes=[
            Volume(type="model", source=model, mount_path=mount_path(model), revision=revision)
            for model, revision in sorted({variant_model(spec, v) for v in spec["variants"]})
        ],
        labels={"project": "agentlab", "experiment": name},
    )
    record = {
        "job_id": job.id,
        "run_id": run_id,
        "flavor": spec["flavor"],
        "sha": sha,
        "spec": a.spec,
        "submitted": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "url": getattr(job, "url", None),
    }
    with (ROOT / "experiments/jobs.jsonl").open("a") as f:
        f.write(json.dumps(record) + "\n")
    print(json.dumps(record, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit")
    s.add_argument("spec")
    s.add_argument("--dry-run", action="store_true")
    for name in ("status", "logs"):
        sub.add_parser(name).add_argument("job_id")
    sub.add_parser("fetch").add_argument("run_id")
    a = ap.parse_args()
    api = HfApi()
    if a.cmd == "submit":
        submit(a)
    elif a.cmd == "status":
        print(api.inspect_job(job_id=a.job_id).status)
    elif a.cmd == "logs":
        for line in api.fetch_job_logs(job_id=a.job_id):
            print(line)
    elif a.cmd == "fetch":
        snapshot_download(
            results_repo(api), repo_type="dataset", allow_patterns=[f"runs/{a.run_id}/*"], local_dir=ROOT
        )
        print(ROOT / "runs" / a.run_id)


if __name__ == "__main__":
    main()
