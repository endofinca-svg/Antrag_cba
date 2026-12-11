#!/usr/bin/env python3
"""Assemble the final report from recorded, independently inspectable results."""
from pathlib import Path
import csv,json
import numpy as np
from scipy.stats import binomtest
from hints import wilson_interval
ROOT=Path(__file__).resolve().parents[1]

def sci(x):
    a,b=f'{x:.2e}'.split('e')
    return a+r'\times10^{'+str(int(b))+'}'

def read(name):return json.loads((ROOT/name).read_text())
def tab(head,rows):
    return '| '+' | '.join(head)+' |\n| '+' | '.join(['---']*len(head))+' |\n'+''.join('| '+' | '.join(map(str,r))+' |\n' for r in rows)
def paired(rows,mode,reference='baseline',p10=.01):
    selected={m:{int(r['key_id']):int(r['recovered']) for r in rows if r['mode']==m and float(r['p10'])==p10} for m in [reference,mode]}
    a,b=selected[reference],selected[mode]
    gains=sum(b[k]>a[k] for k in a);losses=sum(b[k]<a[k] for k in a)
    return {'gains':gains,'losses':losses,'p':float(binomtest(gains,gains+losses,.5).pvalue) if gains+losses else 1.}

def main():
    first=read('results/hints_confirm_summary.json')['summary']
    tail=read('results/hints_confirm_tail_summary.json')['summary']
    integer=sorted(first+tail,key=lambda r:(r['p10'],r['mode']))
    assert len(integer)==9 and all(r['test_keys']==100 for r in integer)
    original=read('results/hints_spectral_summary.json')['summary']
    ft=read('results/float_joint_test.json')['summary'];fc=read('results/float_joint_confirm.json')['summary']
    lattice=read('results/lattice_oracle.json')['summary']
    rows=[]
    for prefix in ['hints_confirm','hints_confirm_tail']:
        rows+=list(csv.DictReader((ROOT/f'results/{prefix}_trials.csv').open()))
    pairing={m:paired(rows,m) for m in ['hinge','center']}
    out={'integer_confirmation':integer,'integer_paired':pairing,'expanded_initial':ft,'expanded_confirmation':fc,'lattice_conditional':lattice}
    (ROOT/'results/final_summary.json').write_text(json.dumps(out,indent=2)+'\n')
    it=[]
    for p in [.01,.05,.1]:
        a=[next(r for r in integer if r['p10']==p and r['mode']==m) for m in ['baseline','hinge','center']]
        it.append([f'{p:.0%}']+[f"{r['recovered']}/100" for r in a])
    ot=[]
    for p in [.01,.05,.1]:
        a=[next(r for r in original if r['p10']==p and r['mode']==m) for m in ['baseline','hinge','center']]
        ot.append([f'{p:.0%}']+[f"{r['recovered']}/100" for r in a])
    fl=[]
    for p in [.01,.05,.1]:
        a=next(r for r in ft if r['p10']==p);b=next(r for r in fc if r['p10']==p);k=a['exact_fg_keys']+b['exact_fg_keys'];ci=wilson_interval(k,200)
        fl.append([f'{p:.0%}',f"{a['exact_fg_keys']}/100",f"{b['exact_fg_keys']}/100",f'{k}/200',f'{ci[0]:.1%}–{ci[1]:.1%}'])
    lt=[]
    for d in [8,12,16,24,32,48]:
        a=next(r for r in lattice if r['d']==d and not r['pruning']);b=next(r for r in lattice if r['d']==d and r['pruning'])
        lt.append([d,a['m'],f"{a['successes']}/100",f"{b['successes']}/100",f"{b['paired_common_node_ratio']:.2f}×"])
    extra=''
    ab=[]
    for name,label in [('float_joint_no_byte.json','去掉 int8 似然'),('float_joint_no_integrality.json','去掉平方整数距离惩罚')]:
        j=read('results/'+name)['summary']
        ab.append([label]+[f"{next(r for r in j if r['p10']==p)['exact_fg_keys']}/100" for p in [.01,.05,.1]])
    results=r'''## 9.1 协议、数据与复现范围

原数据为 240 把官方实现密钥：前 100 把训练边缘先验，100–199 为初次测试，200–239 为开发保留；谱候选使用其中 8 把开发密钥，浮点候选使用其中 20 把。再用不同固定种子生成 100 把独立确认密钥，与原批次无重复。确认前冻结参数、候选数、枚举预算和纠错策略；协议记录于 `results/confirmation_protocol.json`。

所有翻转实验都以 $p_{10}=P(\widetilde b=0\mid b=1)$、$p_{01}=P(\widetilde b=1\mid b=0)$ 定义。下面主表统一 $p_{01}=0.001$，即 **0.1%**；$p_{10}$ 分别为 1%、5%、10%。公钥完整、字段定位与格式已知、不同存储位置的翻转相互独立，恢复器知道信道参数。

240+100 把密钥全部通过独立整数 NTRU、公钥、最终环带和缓存关系检查。字节生成、模消元、投影格对应、GS 剪枝、FFT 排列与候选优化均有独立检查。所有随机种子、逐实例记录、源文件哈希和固定版本均随包提供。

## 9.2 真实整数残留：谱结构能否产生更可靠的 hint

这组只提供受损 int8 的 $f,g$ 与完整公钥。各方法都取前 520 个可观测分数位置，并使用同一个最多两处错误的公钥校验修正器。新确认集采用预先冻结的前四候选失败后扩至前十六候选，扩展条件只看是否已找到合法结果，不看真值。

**独立新批次的精确 $(f,g)$ 恢复数：**

'''+tab(['$p_{10}$','字节基线','环带越界惩罚','中心能量启发式'],it)+'''
这是真实含噪输入的端到端恢复，未向恢复器提供正确位置。成功最终通过模线性补全获得，不经过格枚举。局部分数只决定搜索顺序与猜测集合；真正的合法性由公钥校验与最终验证确定。

在 1%% 条件下，环带越界惩罚相对同批基线新增成功 %d 把、丢失 %d 把；配对精确二项检验 $p=%s$。中心启发式新增 %d 把、丢失 %d 把，$p=%s$。因此这里有直接的恢复率增益证据，而不仅是错误检测率改善。确认表的中心结果仍应标为分布启发式，不是硬环带的严格推论。

'''%(pairing['hinge']['gains'],pairing['hinge']['losses'],sci(pairing['hinge']['p']),pairing['center']['gains'],pairing['center']['losses'],sci(pairing['center']['p']))+'''初次测试的固定四候选版本如下，保留原始结果而不以新回退策略覆盖：

'''+tab(['$p_{10}$','字节基线','环带越界惩罚','中心能量启发式'],ot)+'''
初次实验与新确认实验的替代候选上限不同，不能把两表合并估计同一个成功概率。各表内部的配对对比使用同一修正器，具有可比性。

此外，单纯提高置信门槛并不能解决问题：原测试中，5%/0.1% 噪声下完整字节后验门槛 0.99 仅选出平均 89.82 个 hint；门槛 0.9 选出 693.77 个，但平均含 27.73 个错误。前者不足以直接补全，后者使硬代入方程不相容。对 100 把密钥的累计错误 hint 需与单系数准确率区分。

## 9.3 正确 hint 条件下的低维格与谱剪枝

这里由评价端预先提供 $n-d$ 个真实 $f$ 系数和 $m$ 个真实 $g$ 系数，属于明确的条件实验。它隔离检验降维构造和剪枝，不能与上一表的真实噪声成功率相加或串接。

每组 100 把密钥，固定球半径平方 $R^2=40d$，每次至多处理 100,000 个节点；全部 600 个真值均位于预先规定的球内。两种枚举具有相同输入和访问顺序。结果：

'''+tab(['格秩 $d$','真实 $g$ hint 数 $m$','普通枚举','投影谱剪枝','共同成功样本节点比'],lt)+'''
“节点比”为两算法均成功的配对样本上普通总节点数除以谱剪枝总节点数；不是对截断失败实例臆测的完整复杂度比。预算未完成的运行明确记为未恢复，而不是证明不可恢复。

16 维时，从 59/100 提升到 97/100；共同成功样本约减少 5.01 倍节点。全局总范数控制在 12、16 维各 100 个实例中均不比既有球界更强，节点数完全不变，说明这里的增益来自逐嵌入上界，而非单纯总范数。交替执行顺序的串行 10-key 对照得到约 4.94 倍节点和 4.89 倍时间改善。48 维没有成功率改善，计时也可能变慢，不能宣称所有规模均加速。

![同一批16维实例的配对节点数，预算端点表示截断。](figures/lattice_paired_nodes.png){width=70%}

## 9.4 实际扩展密钥残留：完整恢复

这组增加前述六组真实缓存，并冻结高位半径 2、12 个候选、三轮扫描及权重 20。相同配置在原测试和独立确认各 100 把密钥上运行：

'''+tab(['$p_{10}$','原测试','独立确认','合计','合计 Wilson 95% 区间'],fl)+'''
所有被计成功的结果都与原始 $f,g$ 完全相同并通过公钥验证，没有将“公钥通过但原始值错误”计作精确恢复。两批输入使用不同密钥种子和不同噪声种子。合计区间仅针对该软件信道与固定输入模型，不是物理攻击成功概率。

恢复计算约为每把 0.04–0.07 秒，采用本环境四个 Numba 线程；该数字主要包含候选解码和坐标优化，不包含物理采集、文件读取、完整噪声生成、编译及后续签名重建。初次运行的 JIT 可能进入首项计时，因此不把毫秒级差异作为主要贡献。

固定原测试集的消融结果为：

'''+tab(['配置',r'$p_{10}=1\%$',r'$p_{10}=5\%$',r'$p_{10}=10\%$'],ab)+'''
这说明受损 int8 信息有显著额外价值；额外平方整数距离项并未证明有效。还不能由扩展路线的高成功率推断 ANT-RAG 环带优于 Falcon/Mitaka：相关 GSO 恒等式具有更一般的 NTRU 来源，本次没有实现并重跑这些方案的专门冷启动恢复器。

## 9.5 完整签名验证与失败边界

恢复器输出中通过公钥验证的实际候选被重新写入 C 包装器；包装器只收到候选 $f,g$，没有收到真实 $F,G$ 或任何真实缓存。它重新求解 NTRU、展开对象并签署新消息。本次 899/899 个成功组合实例均通过重建与签名验证，其中扩展缓存 573 个、原整数谱实验 155 个、独立确认整数谱实验 171 个。验证记录位于 `results/recovered_signing_verification.json`，按数据批次、噪声与算法区分；输入来自实际恢复输出，不只是额外供应真值的条件测试。

此处运行次数会重复包含同一密钥在不同噪声或算法下的结果，因此签名总通过数不能当作独立密钥样本数。失败候选和预算耗尽均保留在原始表中。

![三类实验分别回答真实 hint、条件枚举和扩展缓存恢复的问题。](figures/recovery_overview.png){width=100%}
'''
    conclusion='''本次得到三个相互区分的实证结论。

第一，**经过精确系数 hint 构造低维仿射格的路线正确，环带导出的谱上界能显著减少部分规模的枚举节点**；已有真实 512 维方案上的条件性证明与实测，不只是小参数替代实验。

第二，**ANT-RAG 谱结构能够改善真实整数残留的 hint 质量，并经相同纠错与公钥补全提高完整恢复率**。这一点已有独立确认数据。高噪声仅整数场景仍然困难，当前有限候选和两处修正没有解决普遍的 5%–10% 恢复问题。

第三，**真实扩展密钥的重复与派生缓存更有恢复价值**。固定配置在 5%/0.1% 信道下达到 199/200，在 10%/0.1% 下达到 174/200；恢复结果能够真正重建签名对象。其主要收益来自实现编码冗余，不能全部归于环带几何或低维格。

因此不应把当前结果包装成“靠幅度 hint 降维，再靠环带枚举达到 99.5%”。目前有效的真实噪声链条包括谱评分后校验补全，以及扩展缓存联合解码；低维格阶段的最清晰证据来自单独的正确 hint 条件实验。尚需研究如何在更少缓存、更多错误 hint 情况下稳定进入该格分支。

若继续发展为论文，优先补充：(1) 与同等存储输入的 FrozenTRU 或其他实现专门恢复器公平比较；(2) 省略重复副本、相关位翻转、未知信道参数和跨平台布局的鲁棒性；(3) 正确 hint 供给与格维数的真实连接；(4) 更大独立样本与物理内存采集。形式化的全双侧环带内部剪枝、全部浮点算术认证和新颖性定论仍未完成，不能用当前数字代替这些工作。
'''
    template=ROOT/'report_template.md'
    if not template.exists():template.write_text((ROOT/'REPORT_zh.md').read_text())
    text=template.read_text().replace('<!-- RESULTS_INSERT -->',results).replace('<!-- CONCLUSION_INSERT -->',conclusion)
    lead='''\n**结果预览。** 独立确认中，仅整数残留在 1%/0.1% 噪声下，字节基线、环带越界惩罚、中心能量启发式分别完整恢复 22、56、91 把／100 把。实际扩展缓存联合解码在 5%/0.1% 下两批合计恢复 199／200 把。另在正确 hint 条件下，16 维谱剪枝使相同节点预算内的恢复由 59／100 提升至 97／100。三组结果的输入与前提不同，报告全程分别列示。\n\n'''
    text=text.replace('# 研究问题与判定口径',lead+'# 研究问题与判定口径')
    (ROOT/'REPORT_zh.md').write_text(text)
    print(json.dumps({'confirmation_integer':it,'expanded':fl,'paired':pairing},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
