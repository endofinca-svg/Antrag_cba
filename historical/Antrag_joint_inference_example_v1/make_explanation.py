from pathlib import Path
import json,math,zipfile
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
ROOT=Path(__file__).resolve().parent
D=json.loads((ROOT/'example_trace.json').read_text());T=np.load(ROOT/'iteration_trace.npz');O=np.load(ROOT/'noisy_example.npz');R=np.load(ROOT/'posthoc_reference.npz')
font=fm.FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc');fm.fontManager.addfont(font.get_file())
plt.rcParams.update({'font.family':font.get_name(),'font.size':11,'axes.unicode_minus':False,'axes.spines.top':False,'axes.spines.right':False})
colors=['#183c6b','#218c8d','#e7a44b','#c75441','#cbd2da']
fig,axes=plt.subplots(1,2,figsize=(12.8,4.8),gridspec_kw={'width_ratios':[1.04,1]})
x=np.arange(5);w=.35
for p,label,color,offset in [(0,'f',colors[0],-w/2),(1,'g',colors[1],w/2)]:
 r=D['polynomials'][p];y=[r['raw_errors_posthoc'],r['integer_map_errors_posthoc']]+[s['mode_errors'] for s in r['iteration_errors_posthoc'][:3]]
 bars=axes[0].bar(x+offset,y,width=w,color=color,label=label,zorder=3)
 axes[0].bar_label(bars,padding=3,fontsize=10)
axes[0].set_xticks(x,['受损整数','仅整数初估','联合第1轮','联合第2轮','联合第3轮']);axes[0].tick_params(axis='x',labelsize=10)
axes[0].set_ylim(0,200);axes[0].set_ylabel('错误系数个数（每个多项式共512个）');axes[0].set_title('整个向量：FFT信息逐轮纠正整数候选',loc='left',fontweight='bold',pad=16);axes[0].legend(frameon=False);axes[0].grid(axis='y',alpha=.18,zorder=0)
probs=np.array([np.exp(T['p0_initial_logp' if k==0 else f'p0_t{k}_logp'][92]) for k in range(4)])
selected=[probs[:,128],probs[:,129],probs[:,130],probs[:,131],np.maximum(0,1-probs[:,128:132].sum(axis=1))]
bottom=np.zeros(4)
for data,label,color in zip(selected,['0','1','2','3','其他'],[colors[0],colors[1],colors[2],colors[3],colors[4]]):
 axes[1].bar(np.arange(4),data*100,bottom=bottom*100,width=.65,color=color,label=label);bottom+=data
axes[1].set_xticks(range(4),['仅整数','第1轮','第2轮','第3轮']);axes[1].set_ylim(0,105);axes[1].set_ylabel('算法内部的近似概率（%）');axes[1].set_title('单个系数 f[92]：读到0，最终恢复为3',loc='left',fontweight='bold',pad=16)
axes[1].legend(title='候选整数',ncol=5,frameon=False,loc='upper center',bbox_to_anchor=(.5,-.11),fontsize=10)
fig.suptitle('Antrag-512 实际密钥样本：p01 = 0.1%，p10 = 10%',fontsize=15,fontweight='bold',y=1.01)
fig.text(.02,-.035,'错误数仅在输出后与真值对照；候选概率来自近似推断，并非经过校准的正确率保证。',fontsize=10,color='#555555')
fig.tight_layout(w_pad=3)
fig.savefig(ROOT/'joint_inference_example.png',dpi=180,bbox_inches='tight');fig.savefig(ROOT/'joint_inference_example.pdf',bbox_inches='tight');plt.close(fig)
idx=92;prior=np.exp(T['p0_initial_logp'][idx]);rows=[]
for k in range(4):
 p=np.exp(T['p0_initial_logp' if k==0 else f'p0_t{k}_logp'][idx]);row={'round':k,'p0':float(p[128]),'p1':float(p[129]),'p2':float(p[130]),'p3':float(p[131]),'mode':int(np.argmax(p)-128)}
 if k:row.update(message_mean=float(T[f'p0_t{k}_natural_yx'][idx]/T[f'p0_t{k}_precision_yx']),message_variance=float(1/T[f'p0_t{k}_precision_yx']))
 rows.append(row)
j=58;fftrow={'slot':j,'observed_value':float(O['fft_words'][0,j:j+1].view(np.float64)[0]),'truth_posthoc':float(R['clean_fft'][0,j]),'initial_prediction':float(T['p0_t1_natural_xy'][j]/T['p0_t1_precision_xy']*16),'posterior_mean_by_round':[float(T[f'p0_t{k}_z_mean'][j]*16) for k in range(1,4)]}
r=rows[2]['message_mean'];v=rows[2]['message_variance'];lr=float(prior[131]/prior[130]);fr=math.exp((r-2.5)/v)
small={'key_id_posthoc':66,'integer_index':92,'received_integer':0,'reference_integer_posthoc':3,'integer_probabilities':rows,'fft_example':fftrow,'round2_odds':{'integer_3_over_2':lr,'fft_3_over_2':fr,'combined_3_over_2':lr*fr}}
(ROOT/'explanation_numbers.json').write_text(json.dumps(small,indent=2))
report=r'''# 受损整数与 FFT 联合推断：一个实际恢复例子 v1

本例重放已有的真实 Antrag-512 测试密钥 key66；这是软件比特翻转实验，不是新做的物理冷启动实验。n=512，q=12289，p01=0.1%，p10=10%，比特独立翻转。恢复输入是受损的 int8 f,g 和对应 b10,b11 的 binary64 位串；这里展示的基础前端没有使用公钥、GSO副本或beta缓存来运行迭代。f和g分别执行相同的整数—FFT推断。

追踪通过Python行事件读取原恢复函数的中间变量，没有修改其更新、停止或选候选逻辑。两个输出与之前无真值复跑结果一致。真值、干净缓存只在两个解码输出均确定后读入，用于下面的解释和误差统计。

![实际迭代](joint_inference_example.png)

## 1. 整个向量的实际变化

下表取每轮各系数近似边缘分布的最大概率值组成向量。原程序同时保留均值取整向量作为候选；两种候选不应混同。

| 阶段 | f错误系数数 | g错误系数数 |
|---|---:|---:|
| 原始受损整数 | 171 | 159 |
| 仅使用整数位似然与先验 | 86 | 79 |
| 联合第1轮 | 47 | 38 |
| 联合第2轮 | 17 | 4 |
| 联合第3轮 | 0 | 0 |

算法不会读取这些错误数；它按自己的数值稳定条件继续到f第7轮、g第6轮。最后根据观测评分从历史候选中选择输出。

## 2. 先把每个受损整数变成候选概率

记收到的整数为tilde f_i，候选整数为a，候选范围是[-128,127]。实现使用标准差3.5的取整高斯作为系数先验pi(a)，这是对实际密钥分布的模型近似。初始局部权重是

\[
L_i(a)=\pi(a)\Pr(\widetilde f_i\mid f_i=a).
\]

字节信道概率是8个位概率的乘积，其中

\[
P(0\mid0)=0.999,\quad P(1\mid0)=0.001,\quad
P(0\mid1)=0.1,\quad P(1\mid1)=0.9.
\]

考虑零起始下标f[92]。解码器只看到0，对全部256个候选计算概率。事后检查才知道原值为3，对应字节00000011变成00000000。仅看整数，候选0的概率约79.70%，候选3仅0.554%。此时不能把0固定为正确答案。

## 3. FFT为何能够纠正这个整数

概念上，每个频点是所有系数的线性组合：

\[
\widehat f_k=\sum_{i=0}^{511} f_i\zeta_k^i,\qquad\zeta_k^{512}=-1.
\]

实际程序保存256个复频点的实部与虚部，共512个double槽；频点排列由实现决定。f[92]与FFT数组第92槽没有逐项相等关系。修改一个整数系数会改变多个频点，因此FFT侧提供的是对整条系数向量的一致性约束。

收到的浮点数也不能直接当作正确的数值观测。程序根据位信道，对符号、指数和6个高位尾数枚举；低46位尾数通过条件矩近似处理。原始值候选的指数搜索范围来自固定系数尺度，未使用干净浮点值。它再把整数侧对这个频点的预测分布与浮点位似然相乘。

FFT数组第58个实数槽是实际例子：收到约1.196877e-307，事后原值为29.516176。其指数编码由1027变为3，另有3个尾数位翻转。数值差异虽然巨大，但它对应少量位翻转，而不是一个极不可能的巨大加性噪声。

| 量 | 数值 |
|---|---:|
| 收到的浮点值 | 1.196877e-307 |
| 第1轮前整数侧预测均值 | 36.739566 |
| 第1轮浮点侧更新均值 | 22.613344 |
| 第2轮浮点侧更新均值 | 23.133238 |
| 第3轮浮点侧更新均值 | 29.424472 |
| 从最终恢复整数重新FFT | 29.516176 |

第58槽只是解释浮点侧的例子，并不专门对应f[92]。所有频点一起反馈到所有整数。连续的浮点后验均值不必先达到原64位精度：恢复准确整数后，可以重算FFT缓存。

## 4. 联合迭代实际传递什么

把实现的实数打包FFT线性算子除以16，得到正交矩阵B；令z=Bf。整数侧持有每个系数的概率、均值与方差。利用线性关系预测z，再与每个浮点槽的位似然融合。得到的新增信息通过B的转置反馈到整数侧。

算法采用标量精度的期望一致性近似（EC），不是完整精确贝叶斯计算。每一侧发送信息前会扣除本轮收到的信息，避免简单地把同一证据反复相乘，并以0.5阻尼更新消息。方差使用标量近似；低尾数位也有近似。这些机制提高数值稳定性，但不保证收敛到全局最大后验解。

对整数侧，第t轮的实际更新可写为

\[
q_i^{(t)}(a)\propto L_i(a)
\exp\left(-\frac{(a-r_i^{(t)})^2}{2v_t}\right),
\]

其中r_i和v_t是由FFT侧反馈形成的消息均值与方差，不是真值，也不是单个FFT槽直接逆变换出来的数。L_i始终是最初整数位似然乘先验，不是上一轮后验，因此该式不会直接重复乘入所有旧证据。

对于f[92]，第2轮反馈是

\[
r_{92}^{(2)}=3.0684044612,\qquad v_2=0.1414943179.
\]

在候选3与2之间，仅整数给出的赔率是

\[
\frac{L_{92}(3)}{L_{92}(2)}=0.0817342064.
\]

FFT消息给出的相对因子是

\[
\exp\left(\frac{(2-r)^2-(3-r)^2}{2v}\right)=55.54280425.
\]

两者相乘得到4.539747024，恰好等于该轮近似概率q(3)/q(2)。因此整数观测单独更支持2，但加入FFT一致性后更支持3。

## 5. 一个系数的真实概率演化

这些数值是实现内部的近似边缘概率，不是经外部实验校准后的正确率。

| 阶段 | q(0) | q(1) | q(2) | q(3) | 最大概率候选 |
|---|---:|---:|---:|---:|---:|
'''
for row in rows:
 report+=f"| {'仅整数' if row['round']==0 else '第'+str(row['round'])+'轮'} | {100*row['p0']:.6g}% | {100*row['p1']:.6g}% | {100*row['p2']:.6g}% | {100*row['p3']:.8g}% | {row['mode']} |\n"
report+=r'''

表中仅展示0、1、2、3，其他252个整数候选仍包含在归一化中。第一轮虽然改善了估计，仍错选2；第二轮才转到3。解码器在任何一轮都不知道“3是真值”。

同一密钥的f[385]也说明不能过早硬固定：收到3，仅整数时q(3)=97.67%，实际原值却是2；第3轮反馈后q(2)约99.893%，才修正过来。

## 6. 如何选择最终向量

算法记录各轮的最大概率向量和均值取整向量，去重后对完整候选a计算

\[
S(a)=\sum_i\log\pi(a_i)
+\sum_i\log P(\widetilde f_i\mid a_i)
+\sum_j\log P(\widetilde w_j\mid\operatorname{bits}(\operatorname{FFT}(a)_j)).
\]

这里widetilde w是收到的浮点位串。本例为同一native算术路径，评分比较完整64位；这种精确位比较不能直接移植到浮点舍入不同的未知实现。内部候选生成是近似的，评分没有遍历所有整数向量，因此不能称为求出了全局MAP。

f一共生成5个不同候选，以下错误数仍只供事后说明：

| 候选 | 事后错误系数数 | 联合对数评分（越大越好） |
|---|---:|---:|
'''
f=D['polynomials'][0]
for j,(e,s) in enumerate(zip(f['candidate_errors_posthoc'],f['scores'])):report+=f'| {j} | {e} | {s:.6f} |\n'
report+=r'''

算法按评分选择最后一个候选，事后检查它的512个系数全对；g也如此。这一例在联合前端已经恢复完整f和g，因此无需依靠公钥补全来修正剩余错误。本例解释工作机制，不代表所有样本都能在3轮内恢复。

## 7. 代码位置与复现

- decoder/experiment.py：integer_posterior，exact_score。
- decoder/float_posterior.py：float_likelihood_nodes。
- decoder/iterative.py：_fourier_moments，_extrinsic，_integer_moments，recover_iterative。
- trace_example.py：只读取原函数中间变量，恢复完成后才打开evaluation_only。
- iteration_trace.npz：逐轮消息、均值、方差及近似概率。
- example_trace.json、explanation_numbers.json：数值摘要与选定坐标。
- evaluation_only：仅事后评价所用的原值及之前的输出；不作为恢复输入。

在Linux x86-64、Python、NumPy、SciPy、threadpoolctl环境中执行python trace_example.py。绘图另需matplotlib与相应中文字体，执行python make_explanation.py。恢复使用已附的本机FFT动态库。恢复代码、输入均来自此前固定实验；本次只是追踪一个已有样本，没有把它当作新增独立成功样本。
'''
(ROOT/'Antrag_joint_inference_example_v1.md').write_text(report)
with zipfile.ZipFile(ROOT/'Antrag_joint_inference_example_v1.zip','w',zipfile.ZIP_DEFLATED) as z:
 for name in ['trace_example.py','make_explanation.py','noisy_example.npz','iteration_trace.npz','example_trace.json','explanation_numbers.json','Antrag_joint_inference_example_v1.md','joint_inference_example.png','joint_inference_example.pdf']:
  z.write(ROOT/name,name)
 for folder in ['decoder','evaluation_only']:
  for f in (ROOT/folder).rglob('*'):
   if f.is_file() and '__pycache__' not in f.parts:z.write(f,str(f.relative_to(ROOT)))
 z.writestr('decoder/source/','')
print(json.dumps({'report':str(ROOT/'Antrag_joint_inference_example_v1.md'),'figure':str(ROOT/'joint_inference_example.png'),'archive':str(ROOT/'Antrag_joint_inference_example_v1.zip'),'archive_size':(ROOT/'Antrag_joint_inference_example_v1.zip').stat().st_size}))
