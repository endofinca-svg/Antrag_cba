#!/usr/bin/env python3
"""Verify the public Falcon source snapshot without building or handling keys."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def git_hash(kind, data):
    header = kind.encode("ascii") + b" " + str(len(data)).encode("ascii") + b"\0"
    return hashlib.sha1(header + data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--git-ref", help="Also verify that this Git ref records the expected ordinary source tree")
    parser.add_argument("--output", type=Path, help="Write a new verification record; existing records are not overwritten")
    args = parser.parse_args()
    root = args.repo_root.resolve()
    manifest_path = root / "audit/falcon_review/SOURCE.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source = root / manifest["materialized_snapshot"]["directory"]
    expected = manifest["files"]
    failures = []
    checks = []
    expected_names = {row["filename"] for row in expected}
    if len(expected_names) != len(expected):
        failures.append("duplicate_manifest_filename")
    if source.is_symlink() or not source.is_dir():
        failures.append("source_directory_missing_or_symlink")
    entries = list(source.rglob("*")) if source.is_dir() and not source.is_symlink() else []
    actual_names = {str(p.relative_to(source)) for p in entries}
    if actual_names != expected_names:
        failures.append("source_entry_set_mismatch")
    tree_entries = []
    for row in sorted(expected, key=lambda item: item["filename"].encode("utf-8")):
        name = row["filename"]
        if Path(name).name != name or name in (".", "..") or "\\" in name:
            failures.append("invalid_manifest_filename")
            continue
        path = source / name
        check = {"file": name, "regular_file": path.is_file() and not path.is_symlink()}
        if check["regular_file"]:
            data = path.read_bytes()
            blob = git_hash("blob", data)
            digest = hashlib.sha256(data).hexdigest()
            check.update({
                "size_matches": len(data) == row["size_bytes"],
                "git_blob_matches": blob == row["git_blob_sha"],
                "sha256_matches": digest == row["sha256"],
            })
            tree_entries.append(b"100644 " + name.encode("utf-8") + b"\0" + bytes.fromhex(blob))
        check["passed"] = check["regular_file"] and all(
            check.get(key, False) for key in ("size_matches", "git_blob_matches", "sha256_matches")
        )
        checks.append(check)
        if not check["passed"]:
            failures.append("source_file_mismatch:" + name)
    computed_tree = git_hash("tree", b"".join(tree_entries))
    tree_matches = computed_tree == manifest["materialized_snapshot"]["git_tree_sha"]
    if not tree_matches:
        failures.append("source_tree_mismatch")
    git_check = {"requested": args.git_ref is not None}
    if args.git_ref is not None:
        if args.git_ref.startswith("-"):
            parser.error("--git-ref must not begin with '-'")
        proc = subprocess.run(
            ["git", "ls-tree", "-z", args.git_ref, "--", manifest["materialized_snapshot"]["directory"]],
            cwd=root, text=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False
        )
        git_check["returncode"] = proc.returncode
        if proc.returncode == 0:
            records = [x for x in proc.stdout.split(b"\0") if x]
            wanted = ("040000 tree " + computed_tree + "\t" + manifest["materialized_snapshot"]["directory"]).encode()
            git_check["ordinary_tree_matches"] = records == [wanted]
        else:
            git_check["ordinary_tree_matches"] = False
            git_check["error"] = proc.stderr.decode("utf-8", errors="replace").strip()
        if not git_check["ordinary_tree_matches"]:
            failures.append("git_ref_does_not_record_expected_ordinary_tree")
        git_check["ref"] = args.git_ref
    result = {
        "schema_version": 1,
        "scope": "Public source identity only; no build, signature, retention or address observation",
        "status": "passed" if not failures else "failed",
        "file_count": len(checks),
        "source_entry_set_matches": actual_names == expected_names,
        "source_tree_matches": tree_matches,
        "computed_source_tree_sha": computed_tree,
        "files": checks,
        "git": git_check,
        "failures": failures,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(text)
    print(json.dumps({
        "status": result["status"],
        "file_count": result["file_count"],
        "source_tree_sha": computed_tree,
        "git": git_check,
        "failures": failures,
    }, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
