"""Conditional representative selection after exact recovery of f,g.

Enumerate precisely two known NTRU-solver implementations. This is not a blind
f,g recovery experiment and does not enumerate all valid NTRU bases. Selection
accepts candidate objects and corrupted observations, never the producer label.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from channel_models import byte_log_likelihood, corrupt_key, encode_key, key_log_likelihood
from full_key import FullKey
from algebraic_completion import negacyclic, Q

ROOT = Path(__file__).resolve().parent
SETTINGS = [(0.001, p) for p in (0.01, 0.05, 0.1)]
METHODS = ('FG_integer', 'b20_b21_prefix48', 'full_object_prefix48')


def word_prefix_mask(shape, ignore_low_bits=16):
    return np.full(shape, np.uint64(0xffffffffffffffff) << np.uint64(ignore_low_bits),
                   dtype='<u8').view(np.uint8).ravel()


def rank_candidates(candidates, observed_i, observed_cache, p01, p10):
    """Scores depend only on known solver candidates and noisy observations."""
    scores = {name: [] for name in METHODS}
    for candidate in candidates:
        a, c = candidate['coefficients'], candidate['caches']
        scores['FG_integer'].append(byte_log_likelihood(
            np.ascontiguousarray(a[2:]).view(np.uint8).ravel(),
            np.ascontiguousarray(observed_i[2:]).view(np.uint8).ravel(),
            p01, p10, model='independent'))
        scores['b20_b21_prefix48'].append(byte_log_likelihood(
            np.ascontiguousarray(c[2:4]).view(np.uint8).ravel(),
            np.ascontiguousarray(observed_cache[2:4]).view(np.uint8).ravel(),
            p01, p10, model='independent', valid_bitmask=word_prefix_mask((2, 512))))
        scores['full_object_prefix48'].append(key_log_likelihood(
            a, c, observed_i, observed_cache, p01, p10,
            model='independent', ignore_low_bits=16))
    # Deterministic tie-breaking is fixed to the first candidate, never truth.
    return {name: {'scores': values, 'selected_index': int(np.argmax(values)),
                   'tie': bool(values[0] == values[1])}
            for name, values in scores.items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed', type=int, default=51214009)
    args = parser.parse_args()
    started = time.monotonic()
    data = np.load(ROOT/'data/real_keys.npz')
    rows, candidate_records = [], []
    with threadpool_limits(limits=1):
        native, x87 = FullKey('native'), FullKey('x87')
        for key, coefficient_basis in enumerate(data['coefficients']):
            # Known, correctly recovered f,g are the sole inputs to reconstruction.
            f, g = coefficient_basis[:2]
            candidates = [native.reconstruct(f, g), x87.reconstruct(f, g)]
            assert all(candidate is not None for candidate in candidates)
            if np.array_equal(candidates[0]['coefficients'][2:], candidates[1]['coefficients'][2:]):
                continue
            # These checks evaluate reconstruction and never influence ranking.
            assert np.array_equal(candidates[0]['coefficients'], coefficient_basis)
            assert np.array_equal(candidates[0]['caches'].view(np.uint64), data['caches'][key].view(np.uint64))
            for candidate in candidates:
                a = candidate['coefficients']
                assert np.array_equal(a[:2], coefficient_basis[:2])
                determinant = negacyclic(a[0], a[3])-negacyclic(a[1], a[2])
                assert determinant[0] == Q and not np.any(determinant[1:])
            left, right = [c['coefficients'][2:] for c in candidates]
            differing_bits = int(np.unpackbits(left.view(np.uint8) ^ right.view(np.uint8)).sum())
            candidate_records.append({
                'key': key, 'FG_differing_coefficients': int(np.count_nonzero(left != right)),
                'FG_hamming_distance_bits': differing_bits,
                'candidate_order': ['native', 'x87'],
                'object_sha256': [hashlib.sha256(c['object'].tobytes()).hexdigest() for c in candidates],
                'coefficient_candidates': [c['coefficients'].tolist() for c in candidates],
            })
            for producer_index, producer in enumerate(('native', 'x87')):
                original = candidates[producer_index]
                for setting, (p01, p10) in enumerate(SETTINGS):
                    observed_i, observed_cache = corrupt_key(
                        original['coefficients'], original['caches'], p01, p10,
                        [args.seed, key, producer_index], model='independent')
                    ranked = rank_candidates(candidates, observed_i, observed_cache, p01, p10)
                    # Producer index and clean object enter only post-selection evaluation.
                    methods = {}
                    for name, ranking in ranked.items():
                        selected = candidates[ranking['selected_index']]
                        methods[name] = {
                            **ranking, 'selected_solver': ('native', 'x87')[ranking['selected_index']],
                            'FG_exact': bool(np.array_equal(selected['coefficients'][2:], original['coefficients'][2:])),
                            'object_exact': bool(np.array_equal(selected['object'], original['object'])),
                            'true_minus_alternative_score': float(ranking['scores'][producer_index]-ranking['scores'][1-producer_index]),
                        }
                    rows.append({'key': key, 'producer': producer, 'setting': setting,
                                 'p01': p01, 'p10': p10, 'methods': methods})
    assert len(candidate_records) == 16
    assert len(rows) == 96
    summary = []
    for producer in ('native', 'x87', 'combined'):
        for setting, (p01, p10) in enumerate(SETTINGS):
            group = [r for r in rows if r['setting'] == setting and (producer == 'combined' or r['producer'] == producer)]
            methods = {}
            for name in METHODS:
                values = [r['methods'][name] for r in group]
                methods[name] = {
                    'FG_exact': sum(v['FG_exact'] for v in values),
                    'object_exact': sum(v['object_exact'] for v in values),
                    'ties': sum(v['tie'] for v in values),
                    'minimum_true_score_margin': min(v['true_minus_alternative_score'] for v in values),
                }
            summary.append({'producer': producer, 'setting': setting, 'p01': p01,
                            'p10': p10, 'cases': len(group), 'methods': methods})
    result = {
        'experiment': 'conditional known-fg selection between two known solver representatives',
        'conditions': 'f and g are given exactly; no f/g decoding is performed',
        'candidate_solvers': ['native', 'x87'],
        'selection': 'only the 16 keys for which native and x87 return different F,G',
        'candidate_completeness': 'only these two implementations, not all valid NTRU solutions',
        'noise': 'independent bit flips over the whole 59392-byte object',
        'seed': args.seed, 'noise_seed_rule': '[seed,key,producer_index], paired uniform thresholds across settings',
        'threads': 1, 'ambiguous_keys': 16, 'completed_cases': len(rows),
        'total_seconds': time.monotonic()-started, 'summary': summary,
        'candidates': candidate_records, 'samples': rows,
        'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    (ROOT/'conditional_fg_variants_results.json').write_text(json.dumps(result, indent=2))
    combined = [r for r in summary if r['producer'] == 'combined']
    notes = [
        '# 已知 f,g 后的两种NTRU代表元选择：条件实验', '',
        '本实验不进行 f,g 恢复。它条件于 f,g 已经完全正确，只检验能否利用受损内存，在两个已知求解器给出的候选中识别原始 F,G 及其完整缓存对象。结果不得并入主恢复成功率。', '',
        '从同一120把密钥的 f,g 出发，分别调用native和x87 NTRU求解器。有16把的 F,G 输出不同。对这16把的两种完整对象分别作为生产原件，施加三档独立逐位噪声，共16×2×3=96个有歧义案例。每次候选列表均为同两个求解器的输出，评分函数不接收生产端标签、真值或翻转位置。', '',
        '| p01 | p10 | 案例数 | 仅受损 F,G 整数 | 仅 b20/b21 高48位 | 全对象整数+浮点高48位 |',
        '|---:|---:|---:|---:|---:|---:|',
    ]
    for row in combined:
        values = [row['methods'][name]['FG_exact'] for name in METHODS]
        notes.append(f"| {row['p01']*100:g}% | {row['p10']*100:g}% | {row['cases']} | {values[0]}/{row['cases']} | {values[1]}/{row['cases']} | {values[2]}/{row['cases']} |")
    all_methods = {name: [r['methods'][name] for r in rows] for name in METHODS}
    notes += ['', '表中统计原始 F,G 精确恢复。在本实验中，选中正确求解器也选中了同一编译路径产生的完整缓存对象，故对象逐字节恢复计数与上述计数相同；具体计数和评分见JSON。', '',
              '| 排名方法 | 96例精确 F,G | 96例逐字节对象一致 | 评分平局 | 最小真值评分优势 |',
              '|---|---:|---:|---:|---:|']
    for name, values in all_methods.items():
        notes.append(f"| {name} | {sum(v['FG_exact'] for v in values)}/96 | {sum(v['object_exact'] for v in values)}/96 | {sum(v['tie'] for v in values)} | {min(v['true_minus_alternative_score'] for v in values):.3f} |")
    changes = [c['FG_differing_coefficients'] for c in candidate_records]
    bitdist = [c['FG_hamming_distance_bits'] for c in candidate_records]
    notes += ['',
              f"这两个候选相距较远：每对 F,G 有{min(changes)}–{max(changes)}个不同整数系数，原始位串Hamming距离为{min(bitdist)}–{max(bitdist)}比特。因此，成功结果说明这两个具体候选在这些噪声档下容易区分，不能外推为任意接近代表元、任意未知实现或全部NTRU解空间中的原始基底均能恢复。", '',
              '在精确数学中，给第二行增加第一行的倍数 F→F+tf、G→G+tg，不改变GSO第二行。因此GSO2、beta和sigma都由 f,g 决定，不能一般地识别这一shear自由度。实际浮点路径可能留下微小舍入差异，但本实验不把这些数值偶然差异当作普遍识别依据。原始 F,G 整数残留与其 b20/b21 FFT残留，才直接承载第二行代表元的信息。', '',
              '“全对象评分”还包含上述两类直接信息，故它同样成功不能证明GSO/beta/sigma提供了独立的代表元识别收益。仅 F,G 和仅 b20/b21 两项消融用于明确这一边界。', '',
              '本实验的候选枚举范围明确限于native与x87两种已知实现，且以完全正确的 f,g 为输入。它补充了已知 f,g 后的条件阶段证据，没有解决未知求解器的一般搜索问题。', '',
              f"独立噪声种子为{args.seed}，每个key/生产端使用独立流，三档复用同一均匀阈值以配对噪声严重程度。全程限制数值库为1线程，墙钟时间{result['total_seconds']:.3f}秒。", '',
              '复现命令：', '', '```bash', 'python3 conditional_fg_variants.py', '```', '',
              '数据、每例三种评分、候选来源和对象哈希记录于 conditional_fg_variants_results.json。', '']
    (ROOT/'CONDITIONAL_FG_VARIANTS.md').write_text('\n'.join(notes))
    print(json.dumps({'keys': len(candidate_records), 'cases': len(rows), 'seconds': result['total_seconds'],
                      'summary': combined}, indent=2))


if __name__ == '__main__':
    main()
