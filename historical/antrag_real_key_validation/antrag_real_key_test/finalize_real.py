"""Audit frozen outputs and write a report. Truth is used only after decoding."""
import hashlib
import json
from pathlib import Path
import platform
import zipfile

import numpy as np
import scipy
from scipy.stats import beta
from threadpoolctl import threadpool_limits

from experiment import Transform, noise, exact_score
from run_real import summarize

ROOT = Path(__file__).resolve().parent


def conv(a, b):
    c = np.convolve(np.asarray(a, dtype=np.int64), np.asarray(b, dtype=np.int64))
    out = c[:512].copy()
    out[:511] -= c[512:]
    return out


def audit(path, keys, transform):
    result = json.loads(path.read_text())
    assert result['completed'] == result['expected']
    rows = result['samples']
    assert summarize(rows) == result['summary']
    failures = []
    groups = {}
    for row in rows:
        name, key = row['polynomial'], row['key_index']
        true = keys[name][key]
        estimate = np.asarray(row['estimate'], dtype=np.int8)
        locations = np.flatnonzero(true != estimate)
        assert len(locations) == row['errors']['iterative']
        groups.setdefault((row['setting'], key), {})[name] = row
        if len(locations):
            draws = np.random.default_rng(np.random.SeedSequence([
                result['noise_seed'], key, row['poly_index']])).random(72*512)
            obs_i, obs_f, _ = noise(true, keys['b10' if name == 'f' else 'b11'][key],
                                    draws, row['p01'], row['p10'])
            true_score = exact_score(true, obs_i, obs_f, row['p01'], row['p10'], transform)
            selected_score = exact_score(estimate, obs_i, obs_f, row['p01'], row['p10'], transform)
            assert abs(selected_score - max(row['scores'])) < 1e-7
            failures.append({
                'setting': row['setting'], 'key_index': key, 'polynomial': name,
                'wrong_coefficients': len(locations), 'iterations': row['iterations'],
                'last_status': row['last_status'],
                'true_candidate_generated': 0 in row['candidate_errors'],
                'min_candidate_errors': min(row['candidate_errors']),
                'true_score_posthoc_only': true_score,
                'selected_score': selected_score,
                'true_minus_selected_score': true_score - selected_score,
                'coordinates': [{'index': int(i), 'true': int(true[i]),
                                 'read': int(obs_i[i]), 'estimate': int(estimate[i])}
                                for i in locations],
            })
    checks = []
    for (setting, key), pair in sorted(groups.items()):
        assert set(pair) == {'f', 'g'}
        f, g = pair['f']['estimate'], pair['g']['estimate']
        residual = (conv(keys['public_hint'][key], f) - np.asarray(g)) % 12289
        exact = pair['f']['errors']['iterative'] == pair['g']['errors']['iterative'] == 0
        passed = bool(np.all(residual == 0))
        if exact:
            assert passed
        checks.append({'setting': setting, 'key_index': key,
                       'exact_pair': exact, 'public_relation_passed': passed,
                       'nonzero_residual_coefficients': int(np.count_nonzero(residual))})
    zeros = [r for r in rows if r['intact_float'] == 0]
    successes = result['summary'][-1]['methods']['iterative']['pair_success']
    trials = result['summary'][-1]['keys']
    ci = [float(beta.ppf(.025, successes, trials-successes+1)) if successes else 0.,
          float(beta.ppf(.975, successes+1, trials-successes)) if successes < trials else 1.]
    return result, {
        'samples_recounted': len(rows), 'summary_recomputed': True,
        'public_key_checks_are_post_decoding_only': True,
        'public_checks': checks, 'failures': failures,
        'vectors_with_no_intact_double': len(zeros),
        'recovered_vectors_with_no_intact_double': sum(r['errors']['iterative'] == 0 for r in zeros),
        'last_setting_pair_success_clopper_pearson_95': ci,
    }


def main():
    keys = np.load(ROOT/'generation/real_keys.npz')
    with threadpool_limits(limits=1):
        transform = Transform()
        main_result, main_audit = audit(ROOT/'real_holdout_results.json', keys, transform)
        stress, stress_audit = audit(ROOT/'real_stress10_results.json', keys, transform)
    for filename in ['experiment.py', 'float_posterior.py', 'iterative.py']:
        previous = ROOT.parent/'fft_noise_512'/filename
        if previous.exists():
            assert previous.read_bytes() == (ROOT/filename).read_bytes()
    baseline_path = ROOT/'gaussian_baseline_summary.json'
    if not baseline_path.exists():
        baseline = {}
        for name in ['holdout', 'stress10']:
            source = ROOT.parent/'fft_noise_512'/(name+'_results.json')
            old = json.loads(source.read_text())
            baseline[name] = {'summary': old['summary'], 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
        baseline_path.write_text(json.dumps(baseline, indent=2))
    baseline = json.loads(baseline_path.read_text())
    audit_result = {'main': main_audit, 'stress10': stress_audit,
                    'python': platform.python_version(), 'numpy': np.__version__, 'scipy': scipy.__version__}
    (ROOT/'results_audit.json').write_text(json.dumps(audit_result, indent=2))
    gm = json.loads((ROOT/'generation/generation_metadata.json').read_text())
    ss = stress['summary'][0]
    sm = ss['methods']['iterative']
    old = baseline['stress10']['summary'][0]['methods']['iterative']
    lines = [
        '# 真实 Antrag-512 密钥上的整数／FFT 位翻转恢复实验', '',
        '实验日期：2026-12-07。全部数字来自已完成的软件实验，保留全部失败样本。', '',
        f"独立的100把真实密钥在 p01=p10=10% 下，完整恢复 f,g 共 {sm['pair_success']}/100 把；单多项式 {sm['vector_success']}/200；系数正确率 {sm['coefficient_accuracy']*100:.6f}%。上一轮高斯模拟的相应结果为96/100、196/200、99.829102%。这里的完整恢复指原始 f,g 的全部1024个整数系数逐项一致。没有对 F,G 或全部扩展密钥做恢复实验。", '',
        '## 数据与对照设计', '',
        '- 生成120把独立真实密钥，调用原始 mti/antrag 的完整 keygen_full。其频谱拒绝、公钥可逆性检查及 solve_NTRU 失败后的重采样全部保留。源码来源为 https://github.com/mti/antrag ，核心文件的上游Git blob校验见 input_audit.json。',
        '- 实验适配器只接管随机种子初始化和结果导出。每把密钥独立使用48字节操作系统随机种子，经原SHAKE和原PRNG初始化；原采样代码及 randombytes 未修改。所有种子已保存。',
        '- 参数 n=512、q=12289、alpha=1.15、xi=1/3。前20把用于七档测试，后100把用于独立双向10%测试。七档之间复用相同密钥和逐位均匀随机数，因此七档不算七批独立密钥。',
        '- 在真实结构体导出的 int8 f,g 和 binary64 b10,b11 上逐位翻转。p01=Pr(读成1|原为0)，p10=Pr(读成0|原为1)；整数、浮点、符号位、指数位、尾数位使用同一组通道概率，各位独立。',
        '- 所有120把密钥通过精确整数 NTRU恒等式 fG-gF=q、公钥关系 hf=g mod q、四个基底FFT缓存、奇数系数和、第一行GSO复制和频谱范围检查。解码所用FFT与实际 b10,b11 共240个多项式逐64位相同。',
        f"- 真实 f,g 的总体经验均值 {gm['fg_mean']:.8f}，标准差 {gm['fg_std']:.8f}，最小值 {gm['fg_min']}，最大值 {gm['fg_max']}。原先先验是标准差3.5的连续高斯取整，未按真实数据重新拟合。实际密钥有相关性和频谱拒绝约束，不能视为独立高斯采样。", '',
        '## 冻结的恢复流程', '',
        'experiment.py、float_posterior.py、iterative.py 与上一轮逐字节相同。输入仅为受损整数、受损FFT字、通道概率与已知FFT实现。解码器不接收真值、翻转掩码、公钥、F/G、重复GSO缓存或联合环带约束。真值只用于生成扰动、输入缓存核验和输出后的评分统计。', '',
        '整数侧计算全部256个 int8 候选的取整高斯先验与8位通道似然。浮点侧枚举符号、47个指数及最高6个尾数位，共6016个节点；较低46个尾数位以局部均匀先验下的通道后验矩近似。使用 FFT/16 的实正交矩阵，在整数和频域之间迭代传递外信息，标量精度、阻尼0.5、最多20轮。收集历史整数候选，再以原C FFT算出的全部64位及整数8位通道似然加整数先验评分。每个多项式至多41个候选，不枚举全部密钥。', '',
        '这是近似推断与有限候选搜索，不是全局MAP求解器。浮点似然的矩近似、标量精度与有限迭代预算都可能导致失败。候选排序使用完整位串，所以不能直接替换成不同实现的近似FFT位串；跨实现鲁棒性未在本轮测试。', '',
        '## 前20把真实密钥的七档结果', '',
        '| p01 | p10 | 原始整数系数正确率 | 仅整数MAP正确率 | 联合恢复系数正确率 | 完整多项式 | 完整 f,g 对 |',
        '|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for row in main_result['summary']:
        methods = row['methods']; it = methods['iterative']
        lines.append(f"| {100*row['p01']:g}% | {100*row['p10']:g}% | {100*methods['raw_integer']['coefficient_accuracy']:.4f}% | {100*methods['integer_map']['coefficient_accuracy']:.4f}% | {100*it['coefficient_accuracy']:.6f}% | {it['vector_success']}/40 | {it['pair_success']}/20 |")
    lines += ['', '每档20对样本仅用于初步检查，20/20不表示总体成功率必为100%。双向0.1%出现一次错误收敛，双向10%出现一次未完整恢复；均保留，未依据失败调整参数或增加迭代。', '',
              '## 独立100把真实密钥：双向10%', '',
              '| 指标 | 上一轮独立取整高斯 | 本轮真实 Antrag |', '|---|---:|---:|',
              f"| 完整 f,g 对 | {old['pair_success']}/100 | {sm['pair_success']}/100 |",
              f"| 完整512维多项式 | {old['vector_success']}/200 | {sm['vector_success']}/200 |",
              f"| 系数正确率 | {100*old['coefficient_accuracy']:.6f}% | {100*sm['coefficient_accuracy']:.6f}% |",
              f"| 剩余错误系数 | {old['total_wrong_coefficients']} / 102400 | {sm['total_wrong_coefficients']} / 102400 |", '',
              '| 本轮方法 | 系数正确率 | 完整 f,g 对 |', '|---|---:|---:|']
    labels = {'raw_integer':'直接读整数', 'integer_map':'仅整数位通道MAP', 'static_weighted':'静态加权启发式', 'iterative':'迭代联合恢复', 'inverse_fft':'受损浮点直接逆FFT取整'}
    for method, label in labels.items():
        value = ss['methods'][method]
        lines.append(f"| {label} | {100*value['coefficient_accuracy']:.6f}% | {value['pair_success']}/100 |")
    ci = stress_audit['last_setting_pair_success_clopper_pearson_95']
    lines += ['', f"完整对成功率的二项分布Clopper–Pearson 95%区间为 [{100*ci[0]:.2f}%, {100*ci[1]:.2f}%]。两批独立实验不是相同密钥的配对比较；100个样本不足以由小百分点差异断言哪种分布更容易恢复。", '',
              f"本轮平均每个512维多项式有 {ss['mean_intact_float']:.3f} 个完全未翻转的 double 字；{stress_audit['vectors_with_no_intact_double']} 个向量没有任何完整 double 字，其中 {stress_audit['recovered_vectors_with_no_intact_double']} 个仍完整恢复。理论上每字不翻转概率为0.9^64={.9**64:.9f}，512字的期望数为{512*.9**64:.6f}。因此恢复主要利用分散保留的位信息及全局FFT关系，而不是只挑出完整频点作为等式。", '',
              f"平均每个多项式迭代 {ss['mean_iterations']:.3f} 轮，解码器内部计时均值 {ss['mean_seconds_iterative']:.3f} 秒；本批总墙钟时间 {stress['elapsed_seconds']:.3f} 秒，4进程、每进程数值库1线程。内部计时不含静态基线等工作，且受共享环境争用影响，不宜与上一轮直接比较CPU速度。", '',
              '## 失败与独立核验', '',
              '| 批次 | key编号（从0开始） | 多项式 | 输出错误数 | 历史最少错误数 | 轮数 | 真值候选曾生成 | 真值与所选候选的评分差 |',
              '|---|---:|---|---:|---:|---:|---|---:|']
    for batch, audited in [('七档', main_audit), ('独立10%', stress_audit)]:
        for fail in audited['failures']:
            lines.append(f"| {batch} / setting {fail['setting']} | {fail['key_index']} | {fail['polynomial']} | {fail['wrong_coefficients']} | {fail['min_candidate_errors']} | {fail['iterations']} | {'是' if fail['true_candidate_generated'] else '否'} | {fail['true_minus_selected_score']:.2f} |")
    lines += ['', '真值评分及历史候选离真值的错误数仅用于事后诊断，不参与候选选择。较接近真值的候选不一定有更高位似然。七档测试的低噪失败是 key15 的 g[208]：真值-2，受损整数-10，输出-1；5轮后错误稳定且整数方差数值趋零。其真值从未进入候选列表，故完整位似然评分不能凭空选到它。这表明实现仍需改善候选生成及过早确信问题。', '']
    for name, audited in [('七档', main_audit), ('独立10%', stress_audit)]:
        check = audited['public_checks']
        passed = sum(c['public_relation_passed'] for c in check)
        wrong_pass = sum(c['public_relation_passed'] and not c['exact_pair'] for c in check)
        lines.append(f"{name}批次仅在输出后检查公钥关系，共{passed}/{len(check)}对通过；错误输出中有{wrong_pass}对通过。公钥检查没有反馈给解码或用来增补候选。公钥关系通常只验证一致性，实验中的精确恢复结论仍以1024系数真值比较为准。")
    lines += ['', '## 结论与范围', '',
              f"真实 Antrag 密钥上仍有较高恢复率，但本批完整对成功率为{sm['pair_success']}%，比上一轮高斯模拟的96%低{96-sm['pair_success']}个百分点。不能将这两批实验称为性能完全一致，也不能只由这些样本断言差异全部由真实密钥分布引起。结果支持继续研究整数／浮点位信息的联合利用；物理冷启动下的成功率没有在此测试。", '',
              '本轮只改变密钥来源，仍使用已知的独立逐位通道、完整内存布局与匹配的FFT实现。页或行相关错误、突发错误、未知或错配翻转概率、内存片段缺失、跨平台浮点位串差异、完整 F/G 恢复均不属于本轮已完成实验。', '',
              '后续可先利用公钥检查拒绝错误输出，再研究错误收敛的候选补充或重启；这属于待测改进，不能计入当前成功率。', '',
              '## 复现与文件', '',
              '依赖C编译器及 Python 的 numpy、scipy、threadpoolctl。本次实际版本见 results_audit.json。解压后进入 antrag_real_key_test 目录，保留 generation/real_keys.npz 即可直接复现恢复，无须重新生成密钥。', '',
              '```bash', 'python3 run_real.py --keys 20 --workers 4',
              'python3 run_real.py --keys 100 --start-key 20 --only-setting 6 --prefix real_stress10 --workers 4',
              'python3 finalize_real.py', '```', '',
              '若要重现密钥生成，进入 generation 目录执行下列命令。应使用同一浮点编译环境；跨环境位级一致性需要另行确认。', '',
              '```bash', 'python3 build.py', 'python3 generate.py --keys 120 --reuse-seeds', '```', '',
              '- real_holdout_results.json / real_stress10_results.json：所有输出系数、基线错误数、候选评分及迭代记录。',
              '- results_audit.json：独立重计数、公钥输出核验和失败的逐位置诊断。',
              '- input_audit.json：上游核心源码blob和冻结解码器哈希。',
              '- gaussian_baseline_summary.json：上一轮汇总及原结果文件哈希，仅供比较。',
              '- generation/：完整源码、适配器、生成脚本、120把实验密钥与种子、原始导出缓存、生成验证记录。',
              '- manifest_sha256.json：复现包内文件校验表。', '']
    (ROOT/'antrag_real_key_results.md').write_text('\n'.join(lines))
    allowed = {'.py', '.json', '.md', '.c', '.h', '.npz', '.npy'}
    files = sorted(p for p in ROOT.rglob('*') if p.is_file() and p.suffix in allowed
                   and '__pycache__' not in p.parts and p.name != 'manifest_sha256.json')
    manifest = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    mp = ROOT/'manifest_sha256.json'
    mp.write_text(json.dumps(manifest, indent=2))
    with zipfile.ZipFile(ROOT/'antrag_real_key_validation.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
        for p in files + [mp]:
            archive.write(p, Path(ROOT.name)/p.relative_to(ROOT))
    print(json.dumps({'main_pairs': [r['methods']['iterative']['pair_success'] for r in main_result['summary']],
                      'stress': sm, 'ci': ci, 'stress_mean_seconds': ss['mean_seconds_iterative'],
                      'stress_zero_intact': [stress_audit['vectors_with_no_intact_double'], stress_audit['recovered_vectors_with_no_intact_double']],
                      'main_failures': len(main_audit['failures']), 'stress_failures': len(stress_audit['failures']),
                      'report': str(ROOT/'antrag_real_key_results.md'),
                      'zip_bytes': (ROOT/'antrag_real_key_validation.zip').stat().st_size}, indent=2))


if __name__ == '__main__':
    main()
