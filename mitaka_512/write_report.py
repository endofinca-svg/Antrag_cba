from pathlib import Path
from collections import Counter
import json

ROOT=Path(__file__).resolve().parent
data=json.loads((ROOT/'evaluation.json').read_text())
audit=json.loads((ROOT/'input_audit.json').read_text())
summary=data['summary'];generation=data['generation'];rows=data['rows']
assert len(rows)==300 and generation['generated']==100 and audit['distinct_keys']==100
assert len(summary)==3 and all(r['completed']==100 for r in summary)
old=sum(r['original_falcon_completion_works'] for r in audit['keys'])
oldexact=sum(r['original_falcon_completion_exact_four'] for r in audit['keys'])
parities=Counter(tuple(r['fg_parities']) for r in audit['keys'])
over=[r['key_id'] for r in audit['keys'] if max(r['coefficient_max_abs'])>127]
total=sum(r['exact_fg'] for r in rows)
fours=sum(r['exact_four'] for r in rows)
caches=sum(r['exact_expanded'] for r in rows)
functional=sum(r['functional_verified'] for r in rows)
bad=sum(r['false_accept'] for r in rows)
table='\n'.join(f"| 0.1% | {100*r['p10']:g}% | {r['completed']} | {r['exact_fg']}/100 | {r['exact_four']}/100 | {r['exact_expanded']}/100 | {r['false_accept']} |" for r in summary)
timing='\n'.join(f"| {100*r['p10']:g}% | {r['median_round']:g} | {r['max_round']} | {r['mean_inference_and_checks_seconds']:.3f} s | {r['mean_completion_seconds']:.3f} s | {r['mean_seconds']:.3f} s |" for r in summary)
baseline='\n'.join(f"| {100*r['p10']:g}% | {r['integer_map_exact_fg']}/100 | {r['integer_map_mean_errors']:.2f} / 1024 | {r['exact_fg']}/100 |" for r in summary)
intervals='；'.join(f"p10={100*r['p10']:g}%：[{100*r['exact_fg_95pct_CP'][0]:.2f}%, {100*r['exact_fg_95pct_CP'][1]:.2f}%]" for r in summary)
failures={str(r['p10']):r['failures'] for r in summary}
report=fr'''# Mitaka-512：100 把独立 Sage 密钥、三档位翻转恢复实验 v1

实验日期：2026-12-08。本轮实际执行作者的 Sage 密钥生成代码，生成 100 把不同的合法 Mitaka-512 密钥；同一批密钥分别经过三档逐位翻转信道，共 300 个密钥—噪声实例，每档内各位独立。

结果：原始 f、g 精确恢复 {total}/300；四个原始多项式 f、g、F、G 精确恢复 {fours}/300；整份扩展对象逐字节重建 {caches}/300；签名功能验证通过 {functional}/300；错误接受 {bad}。

## 主要结果

p01 表示 0→1 的翻转概率，p10 表示 1→0 的翻转概率。同一密钥的三档实验复用逐位均匀随机数，构成配对比较；不同密钥以及整数、扩展存储区域使用各自独立的噪声种子。

| p01 | p10 | 独立密钥数 | 原始 f、g 全部一致 | 原始 f、g、F、G 全部一致 | 扩展对象逐字节一致 | 错误接受 |
|---:|---:|---:|---:|---:|---:|---:|
{table}

“f、g 全部一致”比较 1024 个整数系数；四多项式比较 2048 个整数系数；扩展对象比较 57344 字节，包含四个 FFT 基底、四个 GSO、四个 beta 与两个 sigma 多项式。恢复的是原始对象，未把仅公钥一致或某个旋转等价密钥记成精确恢复。F、G 与派生缓存通过恢复后的 f、g 重新计算，未作为额外的真值输入。

每档成功率的 Clopper–Pearson 双侧 95% 区间为：{intervals}。这三档复用同一批 100 把密钥，不能当作 300 把独立密钥来计算总体置信区间。

失败密钥编号，按 p10 分类：`{json.dumps(failures,ensure_ascii=False)}`。逐例状态和输出全部保留。

## 密钥来源与合法性

作者仓库为 [espitau/Mitaka-EC22](https://github.com/espitau/Mitaka-EC22/tree/7429ff97fe8054fc2289acbe497104f82c1790ab)，固定提交 `7429ff97fe8054fc2289acbe497104f82c1790ab`。运行 `utility_scripts/keygen_serial.sage`，使用 Sage {', '.join(generation['sage_versions'])} 自带的离散高斯采样器、原 selectfg 和原 computeFG。

参数固定为 n=512、q=12289、sigratio=1.17、m=16、ng=256、thr=2.04、early=False、alg='qf'。没有使用此前的 NumPy 移植版，也没有重复作者的公开预置密钥。每把密钥使用独立生成并保存的 256 位种子。唯一源码兼容性改动是将 `alg is 'qf'` 改为相应的字符串相等判断。

原 Sage 原型的 keygen 在数域中计算 F、G，可能输出带分母的系数；它也没有在返回前执行 C 公钥约定要求的 f 可逆性检查。本轮在外层补足这两项合法性检查。共取得 {generation['outer_attempts']} 次 keygen 返回值，其中拒绝 {generation['nonintegral_or_noninvertible_rejections'].get('nonintegral_basis',0)} 个非整数基底、{generation['nonintegral_or_noninvertible_rejections'].get('f_not_invertible_mod_q',0)} 个 f 模 q 不可逆的输出，最终得到 100 把合法密钥。这是外层返回值计数，不是 selectfg 内部尝试次数。所有拒绝原因和种子均保存；没有因恢复效果不佳而丢弃密钥。

没有另加 g 可逆或 f、g 均为奇数系数和的条件。原生成器返回的合法密钥质量范围为 [{generation['quality_range'][0]:.9f}, {generation['quality_range'][1]:.9f}]，均满足 2.04 阈值。

每把密钥均逐项验证

\[
fG-gF=12289\quad\text{{于 }}\mathbb Z[x]/(x^{{512}}+1),\qquad
hf\equiv g\pmod{{12289}}.
\]

## 逐把转换为 C 预置表示

每把 Sage 输出都写成一份 `c_keys/key_NNN.c`，包含五个真实的 `double[512]` 定义：precomp_b10、precomp_b11、precomp_b20、precomp_b21、precomp_h。100 份源文件均独立编译，并从编译产物读取数组，与 Sage 整数和公钥逐项核对。

这些值再装入作者原来的 C 预计算入口，得到 secret_key。核验结果为 100/100：四个 FFT 块与重新计算结果逐字节一致；第一行 GSO 副本一致；全部扩展缓存有限；原密钥签名验证通过。

整数域的 f、g 在这里按 binary64 编码保存，各为 4096 B；基础 FFT 的 f、g 也各为 4096 B。与 Antrag 的 int8 系数相比，其每个整数的存储冗余不同；相同翻转概率下的成功率不能脱离存储表示直接解释为方案安全性的强弱。

## 恢复流程及必要适配

保留上一轮的整数端和 FFT 端 EC 矩计算、先验、标量精度、0.5 阻尼、6 个高位尾数分箱、历史候选、最多 20 轮，以及每轮公钥补全和签名验证。decoder.py、moments.py、float_posterior.py、float_multi.py 与上一轮逐字节一致，哈希见 frozen_inference.json。本轮未根据恢复结果调参。

本轮实际消费的观测是：受损 double 整数 f、g；受损基础 FFT f、g；完整公钥 h。输入中虽导出并扰动全部选中存储，但恢复似然没有消费 F、G、GSO 副本、beta 或 sigma 的受损字段。没有添加其他噪声档位或恢复分支。

新密钥暴露了旧适配层的两项限制：

1. 旧 Falcon 整数 NTRU 补全器在这 100 把真实 Mitaka 密钥中仅支持 {old}/100，其中原始四多项式一致 {oldexact}/100。两组系数和奇偶分布是：偶/奇 {parities[(0,1)]}，奇/奇 {parities[(1,1)]}，奇/偶 {parities[(1,0)]}。Falcon 求解器要求其底层两个 resultant 为奇数，不能把此要求施加给所有 Mitaka 密钥。本轮恢复阶段改用作者 Sage computeFG，输入仅为当前候选 f、g；不读取原 F、G。
2. 编号 {over} 的合法密钥存在绝对值大于 127 的 F/G 系数，本批最大值为 130。原适配器的 int8 转换不适用。本轮按 Mitaka 实际 double 存储表示接入整数值，保持精确表示。

这是使已有联合推断流程适配新密钥的接口修正。没有通过筛掉上述密钥来维持旧结果。Sage 补全不在不同噪声实例之间缓存答案。

恢复进程与补全进程均拒绝读取 generation、evaluation_only、c_keys 等真值目录；主恢复进程同时拒绝读取噪声种子目录。每个实例先写出结果，再由独立评价程序读取真值比较。

## 初始整数 MAP 对照

下表的初始整数 MAP 只使用系数先验和受损整数位似然，不使用 FFT；直接读取主流程第 0 轮候选进行事后评价，没有另调基线参数。

| p10 | 初始整数 MAP 完整 f、g | 初始平均错误系数数 | 最终完整 f、g |
|---:|---:|---:|---:|
{baseline}

## 轮数与耗时

| p10 | 停止轮数中位数 | 最大停止轮数 | 推断及其他检查均时 | Sage 补全均时 | 单例恢复总均时 |
|---:|---:|---:|---:|---:|---:|
{timing}

按 4 个恢复进程执行，每个数值库使用 1 个计算线程。表中恢复总时间包括 Sage 补全计算，排除服务启动、密钥生成、输入准备和文件写出。Sage 补全采用作者精确数域代码，当前总耗时主要包含这一实现的成本；不能把它误写成 EC 迭代本身的时间。机器环境及版本记录见 system_versions.json 与 sage_packages.json。

## 保存内容

复现包包含 100 把 Sage 原始密钥及种子、100 份 C 预置源文件、300 份受损输入、对应噪声种子与实际翻转计数、300 份逐例恢复轨迹和输出、独立评价结果、源码和环境记录。per_case_results.csv 可逐行查看全部 300 个实例；summary.csv 是三档汇总。

复现步骤见 README.md。可以直接使用已保存的密钥和受损输入复跑恢复，无须重新生成密钥。完整对象精确恢复的结论以这次运行保存的输出为准。
'''
out=ROOT.parent/'Mitaka512_Sage100_results_v1.md'
out.write_text(report)
(ROOT/'Mitaka512_Sage100_results_v1.md').write_text(report)
print(out)
