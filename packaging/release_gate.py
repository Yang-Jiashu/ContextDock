"""Manage explicit release requests on main. The normal pre-existing-draft route remains available."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUEST = "packaging/release.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def api(route, *args):
    return json.loads(run("gh", "api", ("repos/{owner}/{repo}/" + route).rstrip("/"), *args))


def number(value):
    require(type(value) is int and value > 0, "Expected a positive GitHub ID")
    return value


def check_build(commit, workflow, run_id):
    result = api(f"actions/runs/{number(run_id)}")
    require(
        result["repository"]["id"] == result["head_repository"]["id"]
        and result["head_sha"] == commit
        and result["path"] == f".github/workflows/{workflow}.yml"
        and result["event"] == "push"
        and result["head_branch"] == "main"
        and result["conclusion"] == "success",
        f"Expected successful {workflow} run on main at {commit}",
    )


def check_asset_digests(release_id, approval, assets):
    expected = approval["sha256"]
    require(re.fullmatch("[0-9a-f]{64}", expected), "Expected digest of SHA256SUMS")
    require(len(assets) == 15, "Expected the complete download set")
    by_name = {a["name"]: a for a in assets}
    sums = by_name["SHA256SUMS"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "SHA256SUMS"
        run(
            "gh",
            "api",
            "repos/{owner}/{repo}/releases/assets/" + str(number(sums["id"])),
            "-H",
            "Accept: application/octet-stream",
            "--output",
            str(path),
        )
        data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, "Approval does not match SHA256SUMS")
    digests = {"SHA256SUMS": expected}
    for line in data.decode("ascii").splitlines():
        checksum, name = line.split("  ", 1)
        require(name not in digests and re.fullmatch("[0-9a-f]{64}", checksum), "Invalid checksum")
        digests[name] = checksum
    require(len(digests) == len(assets) and digests.keys() == by_name.keys(), "Unexpected assets")
    for name, digest in digests.items():
        asset = by_name[name]
        require(
            asset["state"] == "uploaded" and asset["digest"] == "sha256:" + digest,
            "Unexpected digest for " + name,
        )
    print("Verified all 15 assets of release", release_id)


def apply(request):
    # A legacy request only assembles downloads for an existing draft.
    if "target" not in request:
        require("publish" not in request, "Publication requires an explicit tested target")
        return True
    tag = request["tag"]
    target = request["target"]
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    require(tag == "v" + version and re.fullmatch(r"v\d+\.\d+\.\d+", tag), "Invalid release tag")
    require(re.fullmatch("[0-9a-f]{40}", target), "Expected a full commit SHA")
    run("git", "merge-base", "--is-ancestor", target, "HEAD")
    changed = run("git", "diff", "--name-only", target, "HEAD").splitlines()
    require(
        set(changed) <= {REQUEST, ".github/workflows/release.yml", "packaging/release_gate.py"},
        "The tree has changed since testing",
    )
    for workflow in ("ci", "android", "ios"):
        [run_id] = request[workflow]
        check_build(target, workflow, run_id)
    repo = api("")
    require(repo["default_branch"] == "main", "Use only on the default branch")
    require(api("commits/main")["sha"] == run("git", "rev-parse", "HEAD"), "Superseded request")
    existing = run("git", "tag", "--list", tag)
    if existing:
        require(run("git", "rev-parse", tag + "^{commit}") == target, "Tag has moved")
    else:
        require("publish" not in request, "Publication requires an existing tag")
        api("git/refs", "-f", f"ref=refs/tags/{tag}", "-f", f"sha={target}")
    drafts = [r for r in api("releases?per_page=100") if r["tag_name"] == tag]
    title, body = request["title"], request["notes"]
    require(title and body and not title.startswith("-"), "Release notes are required")
    if not drafts:
        require("publish" not in request, "Expected a draft with verified assets")
        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "notes.md"
            notes.write_text(body, encoding="utf-8")
            print(
                run(
                    "gh",
                    "release",
                    "create",
                    tag,
                    "--verify-tag",
                    "--draft",
                    "--target",
                    target,
                    "--title",
                    title,
                    "--notes-file",
                    str(notes),
                )
            )
        return True
    [release] = drafts
    require(
        not release["prerelease"]
        and release["target_commitish"] == target
        and release["name"] == title
        and release["body"].replace("\r", "").strip() == body.strip(),
        "Existing release does not match request",
    )
    if "publish" not in request:
        require(release["draft"], "Cannot modify a published release")
        return True
    approval = request["publish"]
    assembly = api(f"actions/runs/{number(approval['run'])}")
    sha = assembly["head_sha"]
    require(re.fullmatch("[0-9a-f]{40}", sha), "Expected an assembly commit")
    check_build(sha, "release", approval["run"])
    run("git", "merge-base", "--is-ancestor", sha, "HEAD")
    require(
        json.loads(run("git", "show", f"{sha}:{REQUEST}"))
        == {k: v for k, v in request.items() if k != "publish"},
        "Approval must refer to the exact successful draft request",
    )
    require(number(approval["id"]) == release["id"], "Draft ID mismatch")
    check_asset_digests(release["id"], approval, release["assets"])
    if release["draft"]:
        run("gh", "release", "edit", tag, "--draft=false", "--latest")
    latest = api("releases/latest")
    require(latest["id"] == release["id"] and not latest["draft"], "Check latest release")
    print(latest["html_url"])
    return False


if __name__ == "__main__":
    result = apply(json.loads((ROOT / REQUEST).read_text()))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        print("assemble=" + str(result).lower(), file=output)
