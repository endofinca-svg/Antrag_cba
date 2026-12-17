"""B 组：仅整数观测的猜测基线（Antrag-512）。

解码器只接受带噪声的整数观测 obs_i（(4,512) int8，只用 f,g 两行）、
公开公钥 h、信道参数 (p01,p10) 和公开先验（sigma=3.5 的四舍五入高斯）。
不读取真值、FFT 观测、干净缓存或错误掩码。

方法：
  raw_readback   : 直接把带噪 int8 读回值当作估计（直接猜）。
  marginal_map   : 逐系数后验众数（四舍五入高斯先验 + 位翻转信道的精确后验）。
  guess_verify   : 从逐系数后验出发，按后验概率从高到低枚举候选，
                   用公开关系 g = center(h f) 的 int8 范围/奇偶约束验证。
"""
from __future__ import annotations

import heapq
import time

import numpy as np

from experiment import VALUES, integer_posterior

N = 512
Q = 12289


def raw_readback(obs_i):
    """B0：直接读回带噪整数。"""
    return {'f': np.asarray(obs_i[0], dtype=np.int8).copy(),
            'g': np.asarray(obs_i[1], dtype=np.int8).copy()}


def marginal_map(obs_i, p01, p10):
    """B1：逐系数后验众数（marginal MAP）。"""
    out = {}
    for idx, name in enumerate(('f', 'g')):
        ll, mean, var, imap = integer_posterior(
            np.asarray(obs_i[idx], dtype=np.int8), p01, p10)
        out[name] = imap.astype(np.int8)
    return out


class PublicKeyMap:
    """other = center(multiplier * candidate) mod (x^512+1, 12289) 的公开验证器。"""

    def __init__(self, multiplier):
        h = np.asarray(multiplier, dtype=np.int64) % Q
        H = np.empty((N, N), dtype=np.int64)
        col = h.copy()
        for j in range(N):
            H[:, j] = col
            nxt = np.empty(N, dtype=np.int64)
            nxt[0] = (-col[-1]) % Q
            nxt[1:] = col[:-1]
            col = nxt
        self.H = H
        # 先查 4 个坐标即可几乎无误地排除随机候选
        self.check_rows = np.ascontiguousarray(H[[0, 1, 2, 3]])

    def multiply(self, a):
        out = (self.H @ np.asarray(a, dtype=np.int64)) % Q
        return np.where(out > Q // 2, out - Q, out)

    def verify(self, candidate):
        """公开关系验证：other 全系数在 int8 范围内，且两者系数和均为奇数。"""
        candidate = np.asarray(candidate, dtype=np.int64)
        other = self.multiply(candidate)
        if not np.all((other >= -128) & (other <= 127)):
            return False, None
        if (int(candidate.sum()) % 2 == 0) or (int(other.sum()) % 2 == 0):
            return False, None
        return True, other.astype(np.int8)


def _candidate_lists(ll, logdrop, max_values, u_max):
    """每个系数的候选值列表，并选出后验最不确定的 u_max 个位置。"""
    order = np.argsort(-ll, axis=1)
    sll = np.take_along_axis(ll, order, axis=1)
    vals = VALUES[order]
    values, logs, margins = [], [], []
    for i in range(N):
        d = sll[i, 0] - sll[i, :]
        k = int(np.searchsorted(d, logdrop, side='right'))
        k = max(1, min(k, max_values))
        values.append(vals[i, :k].astype(np.int64))
        logs.append(sll[i, :k].astype(np.float64))
        margins.append(float(sll[i, 0] - sll[i, 1]))
    variable = [i for i in range(N) if len(values[i]) > 1]
    variable.sort(key=lambda i: margins[i])
    return values, logs, variable[:u_max]


def _center(v):
    v = v % Q
    return v - Q if v > Q // 2 else v


def guess_and_verify(obs_poly, multiplier_map, p01, p10, budget=100000,
                     logdrop=6.0, max_values=4, u_max=32, time_budget=None):
    """B2：后验排序的猜测——验证（单方向）。

    从逐系数后验出发：后验最确定的系数固定为逐系数众数；对最不确定的 u_max
    个系数使用 logdrop 内的候选值（最多 4 个）。用堆按候选的联合后验概率从高到低
    枚举完整整系数向量，每个候选经 PublicKeyMap.verify 验证。
    multiplier_map 为 h（猜 f 得 g）或 h^{-1}（猜 g 得 f）。
    """
    start = time.monotonic()
    ll, mean, var, imap = integer_posterior(np.asarray(obs_poly, dtype=np.int8), p01, p10)
    values, logs, selected = _candidate_lists(ll, logdrop, max_values, u_max)
    base = np.array([values[i][0] for i in range(N)], dtype=np.int64)
    u = len(selected)
    if u == 0:
        ok, other = multiplier_map.verify(base)
        return {'enumerated': 1 if ok else 0, 'accepted': bool(ok),
                'candidate': base.astype(np.int8) if ok else None,
                'other': other, 'seconds': time.monotonic() - start,
                'u_positions': 0, 'time_to_accept': 0.0 if ok else None}
    lengths = [len(values[i]) for i in selected]
    sel_logs = [logs[i] for i in selected]
    deltas = [values[i] - base[i] for i in selected]
    cols = [multiplier_map.check_rows[:, i] % Q for i in selected]
    r0 = multiplier_map.check_rows @ base % Q
    r0 = tuple(int(v - Q if v > Q // 2 else v) for v in r0)
    # 状态用 2 bit/位置 编码（候选值不超过 4 个）
    start_state = 0
    start_score = float(sum(sel_logs[j][0] for j in range(u)))
    heap = [(-start_score, 0, 0, r0)]  # (-score, state_code, last, 4 坐标余数)
    popped = 0
    accepted = None
    accepted_other = None
    t_accept = None
    while heap and popped < budget:
        if time_budget is not None and (popped & 2047) == 0 and popped and \
           time.monotonic() - start > time_budget:
            break
        neg_score, state, last, r = heapq.heappop(heap)
        popped += 1
        if (-128 <= r[0] <= 128 and -128 <= r[1] <= 128 and
                -128 <= r[2] <= 128 and -128 <= r[3] <= 128):
            f = base.copy()
            for j in range(u):
                k = (state >> (2 * j)) & 3
                if k:
                    f[selected[j]] = values[selected[j]][k]
            ok, other = multiplier_map.verify(f)
            if ok:
                accepted = f.astype(np.int8)
                accepted_other = other
                t_accept = time.monotonic() - start
                break
        score = -neg_score
        cur = (state >> (2 * last)) & 3
        lg = sel_logs[last]
        if cur + 1 < lengths[last]:
            ns = state + (1 << (2 * last))
            d = int(deltas[last][cur + 1] - deltas[last][cur])
            col = cols[last]
            nr = (_center(r[0] + d * int(col[0])), _center(r[1] + d * int(col[1])),
                  _center(r[2] + d * int(col[2])), _center(r[3] + d * int(col[3])))
            heapq.heappush(heap, (-(score - lg[cur] + lg[cur + 1]), ns, last, nr))
        for j in range(last + 1, u):
            ns = state | (1 << (2 * j))
            d = int(deltas[j][1] - deltas[j][0])
            col = cols[j]
            nr = (_center(r[0] + d * int(col[0])), _center(r[1] + d * int(col[1])),
                  _center(r[2] + d * int(col[2])), _center(r[3] + d * int(col[3])))
            heapq.heappush(heap, (-(score - sel_logs[j][0] + sel_logs[j][1]), ns, j, nr))
    return {'enumerated': popped, 'accepted': accepted is not None,
            'candidate': accepted, 'other': accepted_other,
            'seconds': time.monotonic() - start, 'u_positions': u,
            'time_to_accept': t_accept, 'heap_remaining': len(heap),
            'lengths_product': int(np.prod([float(l) for l in lengths])) if u else 1}
