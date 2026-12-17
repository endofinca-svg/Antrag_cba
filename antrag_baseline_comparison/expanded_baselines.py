"""C 组：仅扩展（FFT 浮点）观测的猜测基线（Antrag-512）。

解码器只接受带噪声的扩展字段（uint64 原始字，来自 b10/b11 及其副本、beta），
公开公钥 h、信道参数 (p01,p10) 和公开先验（sigma=3.5 的四舍五入高斯，系数范围 int8）。
不读取整数观测、真值、干净缓存或错误掩码。

方法：
  ifft_round            : C0 直接逆 FFT 后四舍五入。
  bayes_coordinate_round: C1 频域逐系数贝叶斯后验均值经正交反变换后取整。
  fft_only_ec (base)    : C2 仅用 b10/b11 的 EC 迭代（与联合方法同一套标量 EC 方程，
                          把整数观测替换为仅有先验，score 只用 FFT 观测与先验）。
  fft_only_ec (full)    : C3 用 b10/b11 + GSO 逐位副本 + beta2 数值关系三个站点。
"""
from __future__ import annotations

import math
import time

import numpy as np

from experiment import LOG_PRIOR, VALUES, VAR_INT_PRIOR
from float_posterior import _log_channel, float_posterior
from structured_decoder import repeated_float_nodes, prefix_channel_score
from iterative import _integer_moments, _fourier_moments, _extrinsic

N = 512
SIGMA_INT = 3.5


def ifft_round(obs_word, transform):
    """C0：观测到的 FFT 字直接逆变换并取整为 int8。"""
    inv = transform.ifft(np.asarray(obs_word, dtype=np.uint64).view(np.float64))
    return np.clip(np.rint(inv), -128, 127).astype(np.int8)


def bayes_coordinate_round(obs_word, p01, p10, transform, top_bits=6):
    """C1：float_posterior 的逐频点后验均值，经正交矩阵转置回系数域后取整。"""
    fp = float_posterior(np.asarray(obs_word, dtype=np.uint64), p01, p10,
                         16 * math.sqrt(VAR_INT_PRIOR), top_bits=top_bits)
    x_mean = transform.matrix.T @ (fp['mean'] / 16)
    return np.clip(np.rint(x_mean), -128, 127).astype(np.int8)


def _prior_only_structured(observations, p01, p10, transform, mode='base',
                           max_iter=20, top_bits=6, prefix_bits=48):
    """仅扩展观测的 EC 迭代（整数因子只保留先验，不使用整数观测）。

    与 structured_decoder.recover_structured 同一套方程与阻尼/停止规则，
    唯一区别是整数似然因子被公开先验取代、候选评分只用扩展观测与先验。
    """
    started = time.monotonic()
    b = transform.matrix
    n = b.shape[0]
    sig = 16 * math.sqrt(VAR_INT_PRIOR)
    log_integer = np.broadcast_to(LOG_PRIOR, (n, len(VALUES))).copy()
    initial_mean = np.zeros(n)
    initial_variance = np.full(n, VAR_INT_PRIOR)
    int_map = np.zeros(n, dtype=np.int64)

    def score(c):
        c = np.asarray(c, dtype=np.int8)
        s = float(LOG_PRIOR[c.astype(int) + 128].sum())
        z = transform.fft(c)
        s += prefix_channel_score(z, observations['base'], p01, p10, prefix_bits)
        if mode in ('duplicate', 'full'):
            s += prefix_channel_score(z, observations['copy'], p01, p10, prefix_bits)
        if mode == 'full':
            s += prefix_channel_score(z / float(observations['beta_scale']),
                                      observations['beta2'], p01, p10, prefix_bits)
        return s

    direct_reads = [observations['base']]
    if mode in ('duplicate', 'full'):
        direct_reads.append(observations['copy'])
    direct = repeated_float_nodes(direct_reads, p01, p10, sig, top_bits)
    direct['nodes'] /= 16
    direct['within_var'] /= 256
    sites = [direct]
    if mode == 'full':
        scale = float(observations['beta_scale'])
        beta = repeated_float_nodes([observations['beta2']], p01, p10, sig / abs(scale), top_bits)
        beta['nodes'] *= scale / 16
        beta['within_var'] *= scale * scale / 256
        beta['within_var'] += (2 ** -40 * np.maximum(np.abs(beta['nodes']), sig / 16)) ** 2
        sites.append(beta)

    site_precisions = np.zeros(len(sites))
    site_naturals = np.zeros((len(sites), n))
    integer_precision = 1 / max(float(initial_variance.mean()), 1e-8)
    integer_natural = integer_precision * (b @ initial_mean)
    previous_mean = initial_mean.copy()
    stable_count = 0
    candidates = [int_map.copy()]
    scores = [score(int_map)]
    seen = {int_map.astype(np.int8).tobytes()}
    history = []
    for iteration in range(max_iter):
        total_p = integer_precision + site_precisions.sum()
        total_h = integer_natural + site_naturals.sum(axis=0)
        updates = []
        skipped = []
        for index, site in enumerate(sites):
            incoming_p = total_p - site_precisions[index]
            incoming_h = total_h - site_naturals[index]
            mean, variance = _fourier_moments(site['nodes'], site['within_var'],
                                              site['log_measure'], incoming_p, incoming_h)
            proposal = _extrinsic(mean, variance, incoming_p, incoming_h)
            updates.append(proposal)
            if proposal is None:
                skipped.append(index)
        for index, update in enumerate(updates):
            if update is not None:
                p, h = update
                site_precisions[index] = .5 * site_precisions[index] + .5 * p
                site_naturals[index] = .5 * site_naturals[index] + .5 * h
        float_p = float(site_precisions.sum())
        if float_p <= 0:
            history.append({'iteration': iteration + 1, 'status': 'nonpositive_all_float_precision',
                            'skipped_sites': skipped})
            break
        float_h = b.T @ site_naturals.sum(axis=0)
        x_mean, x_var, mode_x = _integer_moments(log_integer, float_p, float_h)
        rounded = np.clip(np.rint(x_mean), -128, 127).astype(int)
        for candidate in (mode_x, rounded):
            encoded = np.asarray(candidate, dtype=np.int8).tobytes()
            if encoded not in seen:
                seen.add(encoded)
                candidates.append(candidate.copy())
                scores.append(score(candidate))
        change = float(np.linalg.norm(x_mean - previous_mean) / math.sqrt(n))
        previous_mean = x_mean
        row = {'iteration': iteration + 1, 'status': 'updated',
               'integer_variance': float(x_var.mean()), 'rms_mean_change': change,
               'site_precisions': site_precisions.tolist(), 'skipped_sites': skipped,
               'best_score': max(scores)}
        proposal = _extrinsic(x_mean, x_var, float_p, float_h)
        if proposal is None:
            row['status'] = 'nonpositive_integer_precision'
            history.append(row)
            break
        p, h = proposal
        integer_precision = .5 * integer_precision + .5 * p
        integer_natural = .5 * integer_natural + .5 * (b @ h)
        history.append(row)
        stable_count = stable_count + 1 if change < 1e-7 else 0
        if stable_count >= 3:
            break
    best = int(np.argmax(scores))
    return {'candidate': candidates[best], 'candidates': candidates, 'scores': scores,
            'history': history, 'seconds': time.monotonic() - started,
            'mode': mode, 'method': 'prior-only EC with expanded observations'}


def recover_fft_only_ec(obs_words_pair, p01, p10, transform, mode='base',
                        max_iter=20, top_bits=6, prefix_bits=48):
    """对一个密钥的两个多项式 (f, g) 运行仅扩展观测的 EC。

    obs_words_pair: (w_f, w_g)，分别是 b10、b11 的带噪 uint64 字数组；
    同时读取同对象的副本 (GSO_b10, GSO_b11) 与 beta21/beta20（mode='full'）。
    """
    obs_w = obs_words_pair
    out = {}
    for poly in range(2):
        view = {
            'base': np.asarray(obs_w[poly], dtype=np.uint64),
            'copy': np.asarray(obs_w[4 + poly], dtype=np.uint64),
            'beta2': np.asarray(obs_w[11 if poly == 0 else 10], dtype=np.uint64),
            'beta_scale': 12289 if poly == 0 else -12289,
        }
        out[poly] = _prior_only_structured(view, p01, p10, transform, mode=mode,
                                           max_iter=max_iter, top_bits=top_bits,
                                           prefix_bits=prefix_bits)
    return {'f': out[0]['candidate'].astype(np.int8),
            'g': out[1]['candidate'].astype(np.int8),
            'seconds': out[0]['seconds'] + out[1]['seconds'],
            'iterations': [len(out[0]['history']), len(out[1]['history'])],
            'candidates': [out[0]['candidates'], out[1]['candidates']]}
