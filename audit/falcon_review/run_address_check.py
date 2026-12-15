#!/usr/bin/env python3
"""Falcon-512 阶段 3b：10 次独立进程的地址与间隔观测。

同一二进制、同一调用路径，跑 10 个独立进程；每个进程内覆盖 logn=9 外部
API 区段的全部 12 轮（12 把密钥），在 K/B/S/V 四个边界记录各缓冲的地址。

输出 address/ 目录：10 份 addresses_runNN.json、analysis.json、result.json
以及构建/运行日志与哈希。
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
            "sign.o vrfy.o address_probe.o")
BUFFERS = ["privkey", "pubkey", "sig", "expkey", "tmpkg", "tmpmp",
           "tmpsd", "tmpst", "tmpvv", "tmpek"]
SUITES = ["Test SHAKE256:", "Test encode/decode:", "Test verify:", "Test RNG:",
          "Test floating-point (block):", "Test polynomials:",
          "Test half-Gaussian sampler:", "Test sampler:", "Test sign:",
          "Test keygen:", "Test external API:", "Test NIST KAT (512):",
          "Test NIST KAT (1024):"]
KAT = {"512": "a57400cbaee7109358859a56c735a3cf048a9da2",
       "1024": "affdeb3aa83bf9a2039fa9c17d65fd3e3b9828e2"}

AP_K = """\t\tap_mark(AP_K, logn, i,
\t\t\tprivkey, privkey_len, pubkey, pubkey_len,
\t\t\tsig, sig_len, expkey, expkey_len,
\t\t\ttmpkg, tmpkg_len, tmpmp, tmpmp_len,
\t\t\ttmpsd, tmpsd_len, tmpst, tmpst_len,
\t\t\ttmpvv, tmpvv_len, tmpek, tmpek_len);
"""
AP_B = AP_K.replace("AP_K", "AP_B")
AP_S = AP_K.replace("AP_K", "AP_S")
AP_V = AP_K.replace("AP_K", "AP_V")

PATCHES = [
    ("include", re.compile(r'#include "falcon\.h"\n'),
     '#include "address_probe.h"\n'),
    ("arm", re.compile(r'expkey = xmalloc\(expkey_len\);\n'),
     "\tap_arm(logn == 9);\n"),
    ("K", re.compile(
        r'(falcon_keygen_make\(rng, logn, privkey, privkey_len,\s*\n'
        r'\s*pubkey, pubkey_len, tmpkg, tmpkg_len\);\s*\n'
        r'\s*if \(r != 0\) \{\s*\n'
        r'\s*fprintf\(stderr, "keygen failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), AP_K),
    ("B", re.compile(
        r'(r = falcon_get_logn\(pubkey, pubkey_len\);\s*\n'
        r'\s*if \(r != \(int\)logn\) \{\s*\n'
        r'\s*fprintf\(stderr, "get_logn failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), AP_B),
    ("S", re.compile(
        r'("data1", 5, tmpsd, tmpsd_len\);\s*\n'
        r'\s*if \(r != 0\) \{\s*\n'
        r'\s*fprintf\(stderr, "sign_dyn failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), AP_S),
    ("V", re.compile(
        r'("data1", 5, tmpvv, tmpvv_len\);\s*\n'
        r'\s*if \(r != 0\) \{\s*\n'
        r'\s*fprintf\(stderr, "verify failed: %d\\n", r\);\s*\n'
        r'\s*exit\(EXIT_FAILURE\);\s*\n\s*\}\n)'), AP_V),
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd, log, timeout=600, env=None):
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
    Path(log).write_text(out, encoding="utf-8")
    return {"command": cmd, "cwd": str(cwd), "returncode": rc,
            "timed_out": timed_out,
            "duration_seconds": round(time.time() - started, 6),
            "log": Path(log).name}, out


def apply_patches(text):
    applied = []
    for name, rx, ins in PATCHES:
        hits = list(rx.finditer(text))
        if len(hits) != 1:
            raise SystemExit(f"锚点 {name} 命中 {len(hits)} 次，中止")
        m = hits[0]
        at = m.end(1) if m.groups() else m.end()
        text = text[:at] + ins + text[at:]
        applied.append(name)
    return text, applied


def analyse(runs, n_iter):
    """runs: 每项为该进程的条目列表。"""
    checks = {}
    # 1) 同一迭代内 K/B/S/V 地址是否一致
    stage_invariant = True
    for entries in runs:
        by_iter = {}
        for e in entries:
            by_iter.setdefault(e["iteration"], {})[e["phase"]] = e
        for it, ph in by_iter.items():
            phases = list(ph.values())
            for b in BUFFERS:
                a = {p["buffers"][b]["addr"] for p in phases}
                if len(a) != 1:
                    stage_invariant = False
    checks["stage_invariance_within_iteration"] = stage_invariant

    # 2) 同一进程内各迭代地址是否一致
    iter_invariant = True
    for entries in runs:
        by_b = {b: set() for b in BUFFERS}
        for e in entries:
            if e["phase"] != "S":
                continue
            for b in BUFFERS:
                by_b[b].add(e["buffers"][b]["addr"])
        if any(len(v) != 1 for v in by_b.values()):
            iter_invariant = False
    checks["iteration_invariance_within_process"] = iter_invariant

    # 3) 每个进程取 iteration 0 / phase S 作为代表样本
    reps = []
    for entries in runs:
        for e in entries:
            if e["phase"] == "S" and e["iteration"] == 0:
                reps.append(e)
    checks["representative_sample_count"] = len(reps)

    base = [r["buffers"]["privkey"]["addr"] for r in reps]
    per_buffer = {}
    for b in BUFFERS:
        addrs = [r["buffers"][b]["addr"] for r in reps]
        lens = {r["buffers"][b]["len"] for r in reps}
        deltas = [a - p for a, p in zip(addrs, base)]
        per_buffer[b] = {
            "len": sorted(lens),
            "distinct_addr": len(set(addrs)),
            "addr_min": min(addrs), "addr_max": max(addrs),
            "addr_range_kb": round((max(addrs) - min(addrs)) / 1024, 1),
            "distinct_page_off": len({a & 4095 for a in addrs}),
            "page_off": sorted({a & 4095 for a in addrs}),
            "distinct_delta_from_privkey": len(set(deltas)),
            "delta_min": min(deltas), "delta_max": max(deltas),
            "delta_values": sorted(set(deltas)),
        }

    # 4) 工作区内部偏移与展开体偏移
    inner = {"tmpsd_float_ws_offset": [], "tmpsd_workspace_len": [],
             "expkey_body_offset": [], "int_slot_step": [],
             "stack_minus_heap": []}
    for r in reps:
        lay = r["tmpsd_layout"]
        inner["tmpsd_float_ws_offset"].append(lay["float_ws"] - lay["int_slot0_f"])
        inner["tmpsd_workspace_len"].append(
            lay["workspace_end"] - lay["int_slot0_f"])
        inner["int_slot_step"].append(lay["int_slot1_g"] - lay["int_slot0_f"])
        ek = r["expanded_key_layout"]
        inner["expkey_body_offset"].append(ek["expanded_body"] - ek["header"])
        inner["stack_minus_heap"].append(r["stack_anchor"]
                                         - r["buffers"]["privkey"]["addr"])
    inner_stats = {k: {"distinct": len(set(v)), "values": sorted(set(v))[:6]}
                   for k, v in inner.items()}

    # 5) 相邻缓冲的间隔（按地址排序）
    gaps = []
    for r in reps:
        items = sorted(((r["buffers"][b]["addr"], b,
                         r["buffers"][b]["len"]) for b in BUFFERS))
        for i in range(len(items) - 1):
            cur_addr, cur_name, cur_len = items[i]
            nxt_addr, nxt_name, _ = items[i + 1]
            gaps.append({
                "from": cur_name, "to": nxt_name,
                "gap": nxt_addr - (cur_addr + cur_len),
            })
    gap_stats = {}
    for g in gaps:
        key = f"{g['from']}->{g['to']}"
        gap_stats.setdefault(key, []).append(g["gap"])
    gap_summary = {k: {"distinct": len(set(v)), "values": sorted(set(v))}
                   for k, v in gap_stats.items()}

    return checks, per_buffer, inner_stats, gap_summary, reps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="audit/falcon_review/address")
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--run-prefix", default="",
                    help="运行命令前缀，例如 setarch x86_64 -R 用于关闭 ASLR")
    ap.add_argument("--keep-build", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.output)
    if not out_dir.is_absolute():
        out_dir = REPO / out_dir
    if out_dir.exists():
        raise SystemExit(f"输出目录已存在，拒绝覆盖：{out_dir}")
    out_dir.mkdir(parents=True)
    (out_dir / "runs").mkdir()

    checks = {}
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(REPO),
                          stdout=subprocess.PIPE).stdout.decode().strip()
    tree = subprocess.run(["git", "ls-tree", "HEAD", "--", "audit/falcon"],
                          cwd=str(REPO), stdout=subprocess.PIPE).stdout.decode()
    checks["source_tree_matches_expected"] = EXPECTED_TREE in tree
    if not checks["source_tree_matches_expected"]:
        raise SystemExit("audit/falcon 树与预期不符")

    work = Path(tempfile.mkdtemp(prefix="falcon-addr-"))
    build = work / "build"
    shutil.copytree(SRC, build)
    original = (build / "test_falcon.c").read_text(encoding="utf-8")
    patched, applied = apply_patches(original)
    (build / "test_falcon.c").write_text(patched, encoding="utf-8")
    for f in ("address_probe.c", "address_probe.h"):
        shutil.copy2(REVIEW / f, build / f)
    checks["patches_applied"] = applied == ["include", "arm", "K", "B", "S", "V"]
    (work / "test_falcon.c.orig").write_text(original, encoding="utf-8")
    run(["diff", "-u", str(work / "test_falcon.c.orig"), "test_falcon.c"],
        build, out_dir / "address_observer.patch")

    run(["gcc"] + CFLAGS + ["-dM", "-E", "test_falcon.c"], build,
        out_dir / "compiler_macros.log", timeout=120)
    cc, _ = run(["gcc"] + CFLAGS + ["-c", "-o", "address_probe.o",
                                    "address_probe.c"], build,
                out_dir / "probe_build.log", timeout=120)
    checks["probe_compiled"] = cc["returncode"] == 0
    if not checks["probe_compiled"]:
        print((out_dir / "probe_build.log").read_text(errors="replace"))
        raise SystemExit("探针编译失败")

    b, out = run(["make", "CC=gcc", "LD=gcc", "LIBS=-lm", "OBJ=" + OBJ_LIST,
                  "test_falcon"], build, out_dir / "build.log", timeout=900)
    checks["build_succeeded"] = b["returncode"] == 0
    if not checks["build_succeeded"]:
        print(out)
        raise SystemExit("构建失败")

    base_log = (REVIEW / "baseline" / "run.log").read_bytes()
    runs = []
    run_logs = []
    all_ok = True
    for r in range(1, args.runs + 1):
        env = dict(os.environ)
        env["AP_OUT"] = str(out_dir / f"addresses_run{r:02d}.json")
        cmd = args.run_prefix.split() + ["./test_falcon"]
        e, stdout = run(cmd, build,
                        out_dir / "runs" / f"run{r:02d}.log", timeout=1800,
                        env=env)
        run_logs.append(e)
        ok = (e["returncode"] == 0 and all(s in stdout for s in SUITES)
              and base_log == Path(out_dir / "runs" / f"run{r:02d}.log")
              .read_bytes())
        all_ok = all_ok and ok
        data = json.loads((out_dir / f"addresses_run{r:02d}.json")
                          .read_text(encoding="utf-8"))
        runs.append(data)
        print(f"run {r:02d}/{args.runs}: entries={len(data)} ok={ok}")

    checks["all_runs_exit_zero_and_output_matches_baseline"] = all_ok
    checks["entries_per_run"] = sorted({len(d) for d in runs})
    checks["phases_present"] = sorted({e["phase"] for e in runs[0]})
    n_iter = len({e["iteration"] for e in runs[0]})

    stats_checks, per_buffer, inner_stats, gap_summary, reps = analyse(
        runs, n_iter)
    checks.update(stats_checks)

    status_after = subprocess.run(["git", "status", "--porcelain", "--",
                                   "audit/falcon"], cwd=str(REPO),
                                  stdout=subprocess.PIPE).stdout.decode().strip()
    checks["source_tree_unchanged_after"] = status_after == ""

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
        "gcc": subprocess.run(["gcc", "--version"],
                              stdout=subprocess.PIPE).stdout.decode()
        .splitlines()[0],
        "cflags": CFLAGS,
        "runs": args.runs,
        "run_prefix": args.run_prefix,
        "randomize_va_space": (Path("/proc/sys/kernel/randomize_va_space")
                               .read_text().strip()
                               if Path("/proc/sys/kernel/randomize_va_space")
                               .exists() else "n/a"),
        "iterations_per_run": n_iter,
        "scope": "logn=9 external API section, 12 keys per process, "
                 "K/B/S/V boundaries",
        "probe_reads_memory_content": False,
        "probe_reads_pointer_values": True,
        "aslr_note": "每个 run 是独立的 exec，堆基址由内核随机化",
    }
    (out_dir / "environment.json").write_text(
        json.dumps(env_info, indent=1, ensure_ascii=False), encoding="utf-8")

    analysis = {
        "schema_version": 1,
        "runs": args.runs,
        "iterations_per_run": n_iter,
        "checks": checks,
        "per_buffer": per_buffer,
        "inner_offsets": inner_stats,
        "adjacent_gaps": gap_summary,
        "representative_iteration0_phaseS": [
            {
                "run": i + 1,
                "privkey": r["buffers"]["privkey"]["addr"],
                "tmpsd": r["buffers"]["tmpsd"]["addr"],
                "expkey": r["buffers"]["expkey"]["addr"],
                "float_ws": r["tmpsd_layout"]["float_ws"],
                "float_ws_offset": (r["tmpsd_layout"]["float_ws"]
                                    - r["tmpsd_layout"]["int_slot0_f"]),
                "tmpsd_page_off": r["buffers"]["tmpsd"]["addr"] & 4095,
                "expkey_page_off": r["buffers"]["expkey"]["addr"] & 4095,
                "stack_anchor": r["stack_anchor"],
            }
            for i, r in enumerate(reps)
        ],
        "per_run_buffer_map": [
            {b: {"addr": r["buffers"][b]["addr"],
                 "delta_from_privkey": (r["buffers"][b]["addr"]
                                        - r["buffers"]["privkey"]["addr"])}
             for b in BUFFERS}
            for r in reps
        ],
    }
    (out_dir / "analysis.json").write_text(
        json.dumps(analysis, indent=1, ensure_ascii=False), encoding="utf-8")

    evidence = {}
    for name in ("analysis.json", "address_observer.patch", "build.log",
                 "probe_build.log", "compiler_macros.log",
                 "source_manifest.json", "environment.json"):
        p = out_dir / name
        if p.exists():
            evidence[name] = {"size_bytes": p.stat().st_size,
                              "sha256": sha256_file(p)}
    for i in range(1, args.runs + 1):
        p = out_dir / f"addresses_run{i:02d}.json"
        evidence[p.name] = {"size_bytes": p.stat().st_size,
                            "sha256": sha256_file(p)}

    result = {
        "schema_version": 1,
        "stage": "3b",
        "status": "address_measurement_executed",
        "finished_at_utc": time.strftime("%Y-%m-%dT%H:%M:%S+00:00",
                                         time.gmtime()),
        "git_head": head,
        "source_tree": EXPECTED_TREE,
        "checks": checks,
        "all_checks_passed": all(v for v in checks.values()
                                 if isinstance(v, bool)),
        "commands": {"build": b, "runs": run_logs},
        "artifacts": manifest,
        "evidence_files": evidence,
    }
    (out_dir / "result.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")

    if not args.keep_build:
        shutil.rmtree(work, ignore_errors=True)

    print(json.dumps({"all_checks_passed": result["all_checks_passed"],
                      "checks": checks,
                      "per_buffer": per_buffer,
                      "inner_offsets": inner_stats,
                      "gaps": gap_summary}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())