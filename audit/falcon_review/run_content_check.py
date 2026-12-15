#!/usr/bin/env python3
"""Falcon-512 阶段 3：签名窗口内容完整性测量运行器。

在独立临时副本中编译 audit/falcon，仅对 test_falcon.c 施加已登记的六点插入，
新增 content_probe.c/.h 读取调用者缓冲内容并与独立解码结果比较。

原始 18 个上游文件不改动，既有阶段 1/2 结果不改动，输出写入新目录。

用法：
    python3 audit/falcon_review/run_content_check.py
    python3 audit/falcon_review/run_content_check.py --output audit/falcon_review/content
"""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REVIEW = Path(__file__).resolve().parent
REPO = REVIEW.parents[1]
SRC = REPO / "audit" / "falcon"
EXPECTED_TREE = "9470c307c3d8320f7e4dc670c8d1cf19a7f6f85c"

CFLAGS = ["-Wall", "-Wextra", "-Wshadow", "-Wundef", "-O3"]
OBJ_LIST = ("codec.o common.o falcon.o fft.o fpr.o keygen.o rng.o shake.o "
            "sign.o vrfy.o content_probe.o")

PROBE_CALL_K = """\t\tcp_mark(CP_K, logn, i, privkey, privkey_len,
\t\t\ttmpkg, tmpkg_len, NULL, 0, NULL, 0,
\t\t\tpubkey, pubkey_len, expkey, expkey_len);
"""
PROBE_CALL_B = """\t\tcp_mark(CP_B, logn, i, privkey, privkey_len,
\t\t\tNULL, 0, tmpmp, tmpmp_len, NULL, 0,
\t\t\tpubkey, pubkey_len, expkey, expkey_len);
"""
PROBE_CALL_S = """\t\tcp_mark(CP_S, logn, i, privkey, privkey_len,
\t\t\tNULL, 0, NULL, 0, tmpsd, tmpsd_len,
\t\t\tpubkey, pubkey_len, expkey, expkey_len);
"""
PROBE_CALL_V = """\t\tcp_mark(CP_V, logn, i, privkey, privkey_len,
\t\t\tNULL, 0, NULL, 0, tmpsd, tmpsd_len,
\t\t\tpubkey, pubkey_len, expkey, expkey_len);
"""

# (名称, 正则, 追加内容) —— 每条锚点必须恰好命中一次
PATCHES = [
    ("include", re.compile(r'#include "falcon\.h"\n'),
     '#include "content_probe.h"\n'),
    ("arm", re.compile(r'expkey = xmalloc\(expkey_len\);\n'),
     "\tcp_arm(expkey, expkey_len, (logn == 9));\n"),
    ("K", re.compile(
        r'(falcon_keygen_make\(rng, logn, privkey, privkey_len,\s*\n'
        r'\s*pubkey, pubkey_len, tmpkg, tmpkg_len\);\s*\n'
        r'\s*if \(r != 0\) \{\s*\n'
        r'\s*fprintf\(stderr, "keygen failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), PROBE_CALL_K),
    ("B", re.compile(
        r'(r = falcon_get_logn\(pubkey, pubkey_len\);\s*\n'
        r'\s*if \(r != \(int\)logn\) \{\s*\n'
        r'\s*fprintf\(stderr, "get_logn failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), PROBE_CALL_B),
    ("S", re.compile(
        r'("data1", 5, tmpsd, tmpsd_len\);\s*\n'
        r'\s*if \(r != 0\) \{\s*\n'
        r'\s*fprintf\(stderr, "sign_dyn failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), PROBE_CALL_S),
    ("V", re.compile(
        r'("data1", 5, tmpvv, tmpvv_len\);\s*\n'
        r'\s*if \(r != 0\) \{\s*\n'
        r'\s*fprintf\(stderr, "verify failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), PROBE_CALL_V),
]

SUITES = [
    "Test SHAKE256:", "Test encode/decode:", "Test verify:", "Test RNG:",
    "Test floating-point (block):", "Test polynomials:",
    "Test half-Gaussian sampler:", "Test sampler:", "Test sign:",
    "Test keygen:", "Test external API:", "Test NIST KAT (512):",
    "Test NIST KAT (1024):",
]
KAT = {
    "512": "a57400cbaee7109358859a56c735a3cf048a9da2",
    "1024": "affdeb3aa83bf9a2039fa9c17d65fd3e3b9828e2",
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd, log, timeout=300, env=None):
    started = time.time()
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout,
                              env=env)
        out = proc.stdout.decode("utf-8", "replace")
        rc, timed_out = proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace")
        rc, timed_out = None, True
    entry = {
        "command": cmd,
        "cwd": str(cwd),
        "duration_seconds": round(time.time() - started, 6),
        "returncode": rc,
        "timed_out": timed_out,
    }
    Path(log).write_text(out, encoding="utf-8")
    entry["log"] = Path(log).name
    return entry, out


def apply_patches(text):
    applied = []
    for name, rx, ins in PATCHES:
        hits = list(rx.finditer(text))
        if len(hits) != 1:
            raise SystemExit(
                f"锚点 {name} 命中 {len(hits)} 次，需要恰好 1 次；中止")
        m = hits[0]
        at = m.end(1) if m.groups() else m.end()
        text = text[:at] + ins + text[at:]
        applied.append(name)
    return text, applied


def summarize(probe):
    out = {}
    for p in probe:
        item = {}
        for key in ("encoded_private_key", "keygen_integer_slots",
                    "keygen_F_slot_vs_public_key_h",
                    "makepub_integer_slots", "dynamic_integer_slots",
                    "dynamic_float_slots", "persistent_expanded_key",
                    "dynamic_integer_all_four_full",
                    "dynamic_float_full_slot_count",
                    "integer_float_joint_state"):
            if key in p:
                item[key] = p[key]
        out[p.get("phase")] = item
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="audit/falcon_review/content")
    ap.add_argument("--keep-build", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.output)
    if not out_dir.is_absolute():
        out_dir = (REPO / out_dir)
    if out_dir.exists():
        raise SystemExit(f"输出目录已存在，拒绝覆盖：{out_dir}")
    out_dir.mkdir(parents=True)

    checks = {}
    started = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())

    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(REPO),
                          stdout=subprocess.PIPE).stdout.decode().strip()
    tree = subprocess.run(["git", "ls-tree", "HEAD", "--", "audit/falcon"],
                          cwd=str(REPO), stdout=subprocess.PIPE).stdout.decode()
    status = subprocess.run(["git", "status", "--porcelain", "--",
                             "audit/falcon"], cwd=str(REPO),
                            stdout=subprocess.PIPE).stdout.decode().strip()
    checks["source_tree_matches_expected"] = EXPECTED_TREE in tree
    checks["source_tree_clean_before"] = status == ""
    if not checks["source_tree_matches_expected"]:
        raise SystemExit(f"audit/falcon 树与预期不符：{tree}")

    work = Path(tempfile.mkdtemp(prefix="falcon-content-"))
    build = work / "build"
    shutil.copytree(SRC, build)
    print(f"临时构建目录：{build}")

    original = (build / "test_falcon.c").read_text(encoding="utf-8")
    patched, applied = apply_patches(original)
    (build / "test_falcon.c").write_text(patched, encoding="utf-8")
    for f in ("content_probe.c", "content_probe.h"):
        shutil.copy2(REVIEW / f, build / f)
    checks["patches_applied"] = applied == [
        "include", "arm", "K", "B", "S", "V"]
    (work / "test_falcon.c.orig").write_text(original, encoding="utf-8")

    logs = {}
    diff_entry, _ = run(["diff", "-u", str(work / "test_falcon.c.orig"),
                         "test_falcon.c"], build,
                        out_dir / "content_observer.patch")
    logs["diff"] = diff_entry
    checks["observer_patch_recorded"] = (out_dir / "content_observer.patch").exists()

    pre_entry, _ = run(["gcc"] + CFLAGS + ["-dM", "-E", "test_falcon.c"],
                       build, out_dir / "compiler_macros.log", timeout=120)
    logs["preprocess"] = pre_entry
    macros = (out_dir / "compiler_macros.log").read_text(encoding="utf-8",
                                                         errors="replace")
    checks["fp_backend_native"] = "#define FALCON_FPNATIVE 1" in macros
    checks["avx2_off"] = "#define FALCON_AVX2 0" in macros
    checks["nist_tests_on"] = "#define DO_NIST_TESTS 1" in macros

    cc_entry, _ = run(["gcc"] + CFLAGS + ["-c", "-o", "content_probe.o",
                                          "content_probe.c"],
                      build, out_dir / "probe_build.log", timeout=120)
    logs["probe_compile"] = cc_entry
    if cc_entry["returncode"] != 0:
        print((out_dir / "probe_build.log").read_text(errors="replace"))
        raise SystemExit("探针编译失败")
    checks["probe_compiled"] = True

    build_entry, build_out = run(
        ["make", "CC=gcc", "LD=gcc", "LIBS=-lm", "OBJ=" + OBJ_LIST,
         "test_falcon"], build, out_dir / "build.log", timeout=600)
    logs["build"] = build_entry
    checks["build_succeeded"] = build_entry["returncode"] == 0
    if not checks["build_succeeded"]:
        print(build_out)
        raise SystemExit("构建失败")

    probe_out = out_dir / "probe.json"
    env = dict(os.environ)
    env["CP_OUT"] = str(probe_out)
    run_entry, test_out = run(["./test_falcon"], build,
                              out_dir / "run.log", timeout=1800, env=env)
    logs["run"] = run_entry
    checks["process_exit_zero"] = run_entry["returncode"] == 0
    checks["all_13_suites_completed"] = all(s in test_out for s in SUITES)
    checks["kat_512_matches"] = f"{KAT['512']} done." in test_out
    checks["kat_1024_matches"] = f"{KAT['1024']} done." in test_out

    base_log = REVIEW / "baseline" / "run.log"
    checks["output_matches_stage1_baseline"] = base_log.exists() and \
        base_log.read_bytes() == (out_dir / "run.log").read_bytes()

    probe = []
    if probe_out.exists():
        try:
            probe = json.loads(probe_out.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"probe.json 解析失败：{exc}")
    checks["probe_json_valid"] = isinstance(probe, list) and len(probe) == 4
    checks["probe_phases_kb_sv"] = [p.get("phase") for p in probe] == \
        ["K", "B", "S", "V"]

    status_after = subprocess.run(["git", "status", "--porcelain", "--",
                                   "audit/falcon"], cwd=str(REPO),
                                  stdout=subprocess.PIPE).stdout.decode().strip()
    tree_after = subprocess.run(["git", "ls-tree", "HEAD", "--",
                                 "audit/falcon"], cwd=str(REPO),
                                stdout=subprocess.PIPE).stdout.decode()
    checks["source_tree_unchanged_after"] = (
        status_after == "" and EXPECTED_TREE in tree_after)

    manifest = {}
    for f in sorted(build.iterdir()):
        if f.is_file() and (f.suffix in (".c", ".h", ".o")
                            or f.name == "test_falcon"):
            manifest[f.name] = {"size_bytes": f.stat().st_size,
                                "sha256": sha256_file(f)}
    (out_dir / "source_manifest.json").write_text(
        json.dumps(manifest, indent=1), encoding="utf-8")

    env_info = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "tools": {
            "gcc": subprocess.run(["gcc", "--version"],
                                  stdout=subprocess.PIPE).stdout.decode()
            .splitlines()[0],
            "make": subprocess.run(["make", "--version"],
                                   stdout=subprocess.PIPE).stdout.decode()
            .splitlines()[0],
        },
        "cflags": CFLAGS,
        "obj_list": OBJ_LIST,
        "probe_scope": "logn=9, iteration=0, first COMPRESSED dyn sign, "
                       "immediate positive verify",
        "probe_reads_secret_content": True,
        "probe_modifies_observed_buffers": False,
        "probe_writes_canary_into_expanded_key_buffer": True,
    }
    (out_dir / "environment.json").write_text(
        json.dumps(env_info, indent=1, ensure_ascii=False), encoding="utf-8")

    evidence = {}
    for name in ("probe.json", "run.log", "build.log", "probe_build.log",
                 "compiler_macros.log", "content_observer.patch",
                 "source_manifest.json", "environment.json"):
        p = out_dir / name
        if p.exists():
            evidence[name] = {"size_bytes": p.stat().st_size,
                              "sha256": sha256_file(p)}

    measurements = summarize(probe)
    result = {
        "schema_version": 1,
        "stage": 3,
        "status": "content_measurement_executed",
        "started_at_utc": started,
        "finished_at_utc": time.strftime("%Y-%m-%dT%H:%M:%S+00:00",
                                         time.gmtime()),
        "scope": "Content measurement of caller-owned buffers at K/B/S/V "
                 "for one key and one signature at logn=9, first COMPRESSED "
                 "dynamic signature and immediate positive verification",
        "git_head": head,
        "source_tree": EXPECTED_TREE,
        "patches": applied,
        "checks": checks,
        "all_checks_passed": all(checks.values()),
        "measurements": measurements,
        "commands": logs,
        "artifacts": manifest,
        "evidence_files": evidence,
        "notes": [
            "探针按设计读取秘密内容，但不写入被观察缓冲。",
            "浮点槽位按库自身槽位顺序在同一调用者缓冲内定位，仅用于本次"
            "测量，不构成对外定位规则。",
            "结果只覆盖 logn=9 的一把密钥、一次签名。",
        ],
    }
    (out_dir / "result.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")

    if not args.keep_build:
        shutil.rmtree(work, ignore_errors=True)

    print(json.dumps({
        "all_checks_passed": result["all_checks_passed"],
        "failed_checks": [k for k, v in checks.items() if not v],
        "output": str(out_dir),
    }, indent=1, ensure_ascii=False))
    return 0 if result["all_checks_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())