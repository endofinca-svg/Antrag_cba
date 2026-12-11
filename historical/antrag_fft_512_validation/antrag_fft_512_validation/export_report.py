"""Validate saved estimates and assemble the experiment record."""
from pathlib import Path
import hashlib
import json
import platform
import subprocess
import zipfile

import numpy as np
import scipy
from scipy.stats import beta

ROOT=Path(__file__).resolve().parent


def check(name, expected):
    result=json.loads((ROOT/f'{name}_results.json').read_text())
    assert result['completed']==expected
    data=np.load(ROOT/f'{name}_data.npz')
    truth=data['coefficients']
    for row in result['samples']:
        assert int(np.count_nonzero(np.asarray(row['estimate'])!=truth[row['sample']]))==row['errors']['iterative']
        assert len(row['estimate'])==512
        assert row['iterations']<=20
    return result


def main():
    hold=check('holdout',280)
    stress=check('stress10',200)
    lines=[]
    for row in hold['summary']:
        methods=row['methods']
        lines.append(f"| {100*row['p01']:g}% | {100*row['p10']:g}% | {100*methods['integer_map']['coefficient_accuracy']:.3f}% | {100*methods['static_weighted']['coefficient_accuracy']:.3f}% | {methods['iterative']['vector_success']}/40 | {methods['iterative']['pair_success']}/20 | {row['mean_intact_float']:.3f} | {row['mean_seconds_iterative']:.2f} |")
    ss=stress['summary'][0]
    ms=ss['methods']
    success=ms['iterative']['pair_success']
    low=beta.ppf(.025,success,101-success) if success else 0.
    high=beta.ppf(.975,success+1,100-success) if success<100 else 1.
    failed=[r for r in stress['samples'] if r['errors']['iterative']]
    failure_text='\n'.join(f"| {r['sample']} | {r['errors']['integer_map']} | {r['errors']['iterative']} | {min(r['candidate_errors'])} | {r['iterations']} | {r['last_status']} |" for r in failed)
    zero_words=sum(r['intact_float']==0 for r in stress['samples'])
    zero_success=sum(r['intact_float']==0 and r['errors']['iterative']==0 for r in stress['samples'])
    report=f'''# 512维取整正态系数与 FFT 浮点残留实验

## 本次检验的问题

使用用户指定的分布 f_i,g_i 独立取 round(N(0,3.5²))，长度均为512。整数存为int8，FFT由所附Antrag C实现计算后存为binary64，再对两份原始位串独立扰动。

这是指定分布下的模拟数据。该分布不自动满足实际Antrag密钥生成的接受条件。推断使用取整高斯先验和int8范围，未附加八维实验的[-3,3]范围、奇数和、NTRU公钥或环带条件。

生成使用np.rint。连续分布落在半整数的概率为零。本次生成值均在int8范围内，范围检查通过，未裁剪或重抽系数。取整后的理论方差为12.3333333333333，标准差约3.511885。3.5是取整前标准差。

## 概率与数据布局

p01=P(观测1|原始0)，p10=P(观测0|原始1)。每条向量有4096个整数位和32768个FFT位，共36864位。FFT的512个double对应256个复数，实虚分区。

主验证集为20对独立生成的f,g，共40条向量，seed=51235001。每一档每条向量扰动一次。七档之间对同一向量复用均匀随机数，属于配对比较。主数据实测均值{hold['empirical_mean']:.9f}、标准差{hold['empirical_std']:.9f}，系数范围[{hold['coefficient_min']},{hold['coefficient_max']}]。

开发向量使用不同seed=51235000。方法确定后在主验证集运行。主验证集双向10%结果全成功后，补充100对独立新向量、seed=51235002的双向10%压力测试，保持算法参数不变。补充测试实测均值{stress['empirical_mean']:.9f}、标准差{stress['empirical_std']:.9f}，系数范围[{stress['coefficient_min']},{stress['coefficient_max']}]。

## 实际运行的算法

1. 整数侧对全部int8候选计算取整正态质量与非对称位信道似然。得到每个系数的离散概率，而不提前固定某个坐标。
2. 每个受损double枚举符号、指数和最高6位尾数。枚举47个无偏指数（本配置为-35到11），每个标量6016个候选区间。低46位尾数在局部均匀先验下计算条件均值、方差。原始候选为有限正常数。观测NaN、Inf保留原始位串使用。
3. 以B=FFT/16为实正交变换，在整数域和FFT域间传递近似高斯信息。每次从后验自然参数减去输入参数，减少重复使用先验。精度取标量近似，消息阻尼固定0.5。
4. 最多20轮。均值连续三次RMS变化小于1e-7时停止，非正出站精度停止并记录。精度上限1e8，方差下限按源码固定。历史整数候选最多41条，用实际C FFT重新编码，按全部位的似然加整数先验选最终候选。

这属于有限预算近似搜索，不能等同512维全局最大后验。双精度生成与候选重编码使用同一C实现。完整FFT低位的精确似然用于候选排序，搜索阶段使用连续与离散近似。

浮点低尾数近似为Gaussian条件分量，标量精度近似也会丢失坐标间差异。静态加权回归作为另一基线，使用浮点边际后验的均值方差，存在先验重复使用的启发式性质，报告中不把它称为精确MAP。

恢复函数只接收受损读数、概率与变换。真值仅用于生成扰动和事后统计。正确字数量及翻转mask不参与权重、初始化、候选选择或停止判断。

## 主验证结果

每行40条512维向量，也就是20对f,g。所有系数逐项一致才算整向量恢复，两条向量均恢复才算整对恢复。

| p01 | p10 | 仅整数MAP系数准确率 | 静态加权法系数准确率 | 迭代整向量恢复 | 迭代整对恢复 | 平均完整double数/512 | 平均迭代解码秒/向量 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
{chr(10).join(lines)}

完整的原始整数、直接逆FFT取整、整数MAP、静态加权及迭代方法统计都保存在holdout_results.json。主测试双向10%有{hold['summary'][-1]['budget_exhausted']}条向量用满20轮，其中正确结果可以已在历史候选中出现，预算用满与恢复失败分别统计。

## 双向10%的独立扩大测试

总计100对、200条向量。整数MAP系数准确率为{100*ms['integer_map']['coefficient_accuracy']:.4f}%，静态加权为{100*ms['static_weighted']['coefficient_accuracy']:.4f}%。迭代方法整向量恢复{ms['iterative']['vector_success']}/200，整对恢复{ms['iterative']['pair_success']}/100，系数准确率{100*ms['iterative']['coefficient_accuracy']:.6f}%，共剩{ms['iterative']['total_wrong_coefficients']}个错误系数。

每条向量平均有{ss['mean_intact_float']:.4f}个完整double。{zero_words}条向量完全没有完整double，其中{zero_success}条仍被完整恢复。平均耗时{ss['mean_seconds_iterative']:.3f}秒/向量，平均迭代{ss['mean_iterations']:.3f}轮。{ss['budget_exhausted']}条向量达到20轮预算。

整对恢复率的二项Clopper–Pearson 95%区间约为[{100*low:.2f}%, {100*high:.2f}%]。这只表述指定合成分布、已知独立信道与固定算法条件下的抽样不确定性。

失败明细如下。最少历史错误数用真值事后统计，算法不能使用这个数选择候选。最终选择由完整位似然决定。

| 向量编号 | 整数MAP错误数 | 最终错误数 | 历史候选最少错误数 | 迭代数 | 停止状态 |
| ---: | ---: | ---: | ---: | ---: | --- |
{failure_text}

错误候选的完整位似然不必随系数错误数单调变化。因此在预算内未出现真值时，最终位似然最高候选可能比某条历史候选有更多错误系数。达到20轮后仍在改善，不能据此判定更大预算必然成功或信息已经不足。

## 对八维结果的解释

八维实验可以对已知小范围进行全枚举，512维采用了不同的近似搜索算法。本次数据说明，高维并未在这些噪声档直接消除可恢复信息，而解码算法对结果影响很大。静态方法与迭代方法在同样观测上的差别可由主表直接检查。

按指定取整高斯先验计算，每个系数熵约3.85934 bit，512个独立系数约1975.98 bit。FFT保存32768位确定性编码，可能提供冗余。位数与熵的比较不构成可恢复性证明。

本次尚未验证实际Antrag密钥分布、未知或失配翻转率、存储位相关性、跨实现浮点舍入差异。没有使用GSO副本、公钥或其他扩展密钥字段。

## 复现

Python3、NumPy、SciPy、threadpoolctl、支持所附C源码的C编译器。原实现许可证保留在source/中。

```bash
python3 validate512.py --pairs 20 --workers 4
python3 validate512.py --pairs 100 --seed 51235002 --only-setting 6 --prefix stress10 --workers 4
python3 export_report.py
```

运行会编译libfft.so。两个数据文件保存原始系数和FFT，噪声可以从记录的随机种子与每条向量编号重现。原始观测位串由noise函数生成。JSON逐样本保存最终估计、迭代日志、错误数、完整字数、候选位似然和耗时。运行秒数包含本机4个进程同时执行的影响。
'''
    (ROOT/'REPORT.md').write_text(report)
    metadata={'python':platform.python_version(),'numpy':np.__version__,'scipy':scipy.__version__,
              'compiler':subprocess.check_output(['cc','--version'],text=True).splitlines()[0],
              'sources_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'source').iterdir()},
              'decoder_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'experiment.py',ROOT/'float_posterior.py',ROOT/'iterative.py']}}
    (ROOT/'provenance.json').write_text(json.dumps(metadata,indent=2))
    paths=[ROOT/n for n in ['REPORT.md','experiment.py','float_posterior.py','iterative.py','validate512.py','export_report.py',
                           'holdout_results.json','holdout_data.npz','stress10_results.json','stress10_data.npz','provenance.json']]
    paths+=sorted((ROOT/'source').iterdir())
    with zipfile.ZipFile(ROOT/'antrag_fft_512_validation.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for path in paths:archive.write(path,'antrag_fft_512_validation/'+str(path.relative_to(ROOT)))
    with zipfile.ZipFile(ROOT/'antrag_fft_512_validation.zip') as archive:
        assert archive.testzip() is None
    print('Validated saved estimates and archive.',flush=True)
    print('Stress result',ms['iterative'],'pair95CI',[low,high],flush=True)


if __name__=='__main__':
    main()
