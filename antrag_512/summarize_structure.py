"""Independently recount completed outputs, summarize, and package artifacts."""
import hashlib
import json
from pathlib import Path
import zipfile

import numpy as np
from scipy.stats import beta

from full_key import FullKey
from run_structure import summarize
from algebraic_completion import negacyclic

ROOT=Path(__file__).resolve().parent
LABEL={'native_iid':'原C缓存／独立错误','native_lines':'原C缓存／64字节块相关错误',
       'numpy_iid':'NumPy缓存／独立错误','numpy_lines':'NumPy缓存／块相关错误'}
METHOD={'joint64':'原联合方法','joint48':'原候选仅重排高48位','copies':'加入直接副本',
        'beta':'再加入beta2数值关系','public':'原候选＋代数补全',
        'structure':'增强候选＋代数补全＋全缓存评分'}


def read(path):return json.loads(path.read_text())


def interval(k,n):
    return [float(beta.ppf(.025,k,n-k+1)) if k else 0.,
            float(beta.ppf(.975,k+1,n-k)) if k<n else 1.]


def audit_result(path,data,bridge,numpy_bridge):
    raw=path.read_bytes();result=json.loads(raw)
    assert result['completed']==result['expected']
    assert summarize(result['samples'])==result['summary']
    seen=set();failures=[];counts={};completion_counts={}
    for row in result['samples']:
        key=(row['scenario'],row['setting'],row['key']);assert key not in seen;seen.add(key)
        truth=data['coefficients'][row['key']]
        caches=data['caches'][row['key']] if row['producer']=='native' else numpy_bridge.expand(truth)['caches']
        public=data['public_hint'][row['key']]
        for name,record in row['methods'].items():
            if name not in ('public','structure'):
                estimate=np.array(record['fg_estimate'],dtype=np.int8)
                errors=np.count_nonzero(estimate!=truth[:2],axis=1).tolist()
                assert errors==record['fg_errors']
                assert record['fg_exact']==(sum(errors)==0)
                if not record['fg_exact']:
                    failures.append({'scenario':key[0],'setting':key[1],'key':key[2],
                                     'method':name,'errors':errors})
            elif record['accepted']:
                estimate=np.asarray(record['coefficient_estimate'],dtype=np.int8)
                errors=np.count_nonzero(estimate!=truth,axis=1).tolist()
                assert errors==record['integer_errors']
                assert record['fg_exact']==(sum(errors[:2])==0)
                assert record['four_exact']==(sum(errors)==0)
                expanded=bridge.expand(estimate)
                delta=np.count_nonzero(expanded['caches'].view(np.uint64)!=caches.view(np.uint64),axis=1).tolist()
                assert delta==record['changed_cache_words']
                assert record['object_exact']==(sum(errors)==0 and sum(delta)==0)
                det=negacyclic(estimate[0],estimate[3])-negacyclic(estimate[1],estimate[2])
                assert det[0]==12289 and np.count_nonzero(det[1:])==0
                assert np.all((negacyclic(public,estimate[0])-estimate[1])%12289==0)
                assert np.all((negacyclic(public,estimate[2])-estimate[3])%12289==0)
                assert record['usable'] and np.all(np.isfinite(expanded['caches']))
            else:
                assert not record['fg_exact'] and not record['four_exact']
                failures.append({'scenario':key[0],'setting':key[1],'key':key[2],
                                 'method':name,'no_output':True})
        for name,diagnostic in row['completion'].items():
            c=completion_counts.setdefault(name,{'rows':0,'single_valid_candidate':0,'multiple_valid_candidates':0,
                                                 'zero_valid_candidates':0,'parity_rejections':0,'band_rejections':0,
                                                 'h_noninvertible_cases':0})
            c['rows']+=1
            n=diagnostic['candidates']
            c['single_valid_candidate']+=n==1;c['multiple_valid_candidates']+=n>1;c['zero_valid_candidates']+=n==0
            c['parity_rejections']+=diagnostic['rejected_parity'];c['band_rejections']+=diagnostic['rejected_band']
            c['h_noninvertible_cases']+=not diagnostic['h_invertible']
    return result,{'source_sha256':hashlib.sha256(raw).hexdigest(),'recounted_cases':len(seen),
                   'summary_matches':True,'failures':failures,'completion_counts':completion_counts}


def main():
    data=np.load(ROOT/'data/real_keys.npz');bridge=FullKey('native');nb=FullKey('numpy')
    main_result,main_audit=audit_result(ROOT/'structure_main_results.json',data,bridge,nb)
    stress,stress_audit=audit_result(ROOT/'structure_stress_results.json',data,bridge,nb)
    rerank=read(ROOT/'correlated_rerank_results.json')
    assert rerank['completed']==rerank['expected']==120
    stress_index={(r['scenario'],r['setting'],r['key']):r for r in stress['samples']}
    for row in rerank['samples']:
        original=stress_index[(row['scenario'],row['setting'],row['key'])]
        assert row['original64_estimate']==original['methods']['joint64']['fg_estimate']
        assert row['original64_errors']==original['methods']['joint64']['fg_errors']
        truth=data['coefficients'][row['key'],:2]
        e=np.count_nonzero(np.asarray(row['reranked48_correlated_estimate'])!=truth,axis=1).tolist()
        assert e==row['reranked48_correlated_errors']
        assert (sum(e)==0)==row['reranked48_correlated_fg_exact']
        for i,detail in enumerate(row['details']):
            assert detail['candidate_count']==original['diagnostic']['base'][i]['candidate_count']
            assert detail['selected_matched_index']==int(np.argmax(detail['matched_scores']))
    from rerank_correlated import summarize as summarize_rerank
    assert summarize_rerank(rerank['samples'])==rerank['summary']
    conditional=read(ROOT/'conditional_fg_variants_results.json')
    assert conditional['completed_cases']==96
    x87=FullKey('x87')
    for record in conditional['candidates']:
        k=record['key']
        candidates=[bridge.reconstruct(data['f'][k],data['g'][k]),x87.reconstruct(data['f'][k],data['g'][k])]
        for i,c in enumerate(candidates):
            assert c is not None
            assert c['coefficients'].tolist()==record['coefficient_candidates'][i]
            assert hashlib.sha256(c['object']).hexdigest()==record['object_sha256'][i]
        assert np.count_nonzero(candidates[0]['coefficients'][2:]!=candidates[1]['coefficients'][2:])==record['FG_differing_coefficients']
    for row in conditional['samples']:
        correct=['native','x87'].index(row['producer'])
        for detail in row['methods'].values():
            assert detail['selected_index']==int(np.argmax(detail['scores']))
            assert detail['FG_exact']==(detail['selected_index']==correct)
            assert detail['object_exact']==detail['FG_exact']
    protocol=read(ROOT/'protocol_frozen.json')
    for name,expected in protocol['sha256'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==expected,(name,'frozen algorithm changed')
    sign_main=read(ROOT/'structure_main_sign_check.json');sign_stress=read(ROOT/'structure_stress_sign_check.json')
    for results,audit,sign in [(main_result,main_audit,sign_main),(stress,stress_audit,sign_stress)]:
        assert sign['source_result_sha256']==audit['source_sha256']
        expected=sum(r['methods'][m]['accepted'] and r['methods'][m]['usable'] for r in results['samples'] for m in ['public','structure'])
        assert sign['attempted']==expected
    all_rows=main_result['samples']+stress['samples']
    all_summary=main_result['summary']+stress['summary']
    inference={}
    for scenario in LABEL:
        for setting in range(3):
            rows=[r for r in all_rows if r['scenario']==scenario and r['setting']==setting]
            if not rows:continue
            inference[(scenario,setting)]={method:{'mean_iterations':float(np.mean([p['iterations'] for r in rows for p in r['diagnostic'][method]])),
                                                   'mean_seconds':float(np.mean([p['seconds'] for r in rows for p in r['diagnostic'][method]]))}
                                           for method in ['base','copies','beta']}
    audit={'main':main_audit,'stress':stress_audit,'frozen_hashes_match':True,
           'correlated_rerank_original_candidates_reproduced':120,
           'conditional_known_fg_selections_recounted':96,
           'sign_main':{k:sign_main[k] for k in ['attempted','verified','changed_message_rejected','oversized_signature_rejected']},
           'sign_stress':{k:sign_stress[k] for k in ['attempted','verified','changed_message_rejected','oversized_signature_rejected']}}
    (ROOT/'final_audit.json').write_text(json.dumps(audit,indent=2))
    bridge_info=read(ROOT/'bridge_audit.json');prefix=read(ROOT/'implementation_prefix_audit.json')
    main_counts=[f"{s['methods']['structure']['four_exact']}/{s['keys']}" for s in main_result['summary']]
    line_rows=[s for s in stress['summary'] if s['scenario']=='native_lines']
    old_counts=[f"{s['methods']['joint64']['fg_exact']}/{s['keys']}" for s in line_rows]
    completed_counts=[f"{s['methods']['structure']['four_exact']}/{s['keys']}" for s in line_rows]
    lines=['# Antrag-512 完整扩展私钥：三档非对称噪声的结构增强实验','',
           '本报告仅使用本地生成的Antrag-512测试密钥，n=512、q=12289。三档概率为 p01=0.1%，p10=1%、5%、10%。全部恢复统计来自已完成运行，不删除失败样本。','',
           '三档常规测试的完整四整数恢复依次为'+ '、'.join(main_counts)+'。原生缓存的块相关错误组，原方法f,g整对恢复为'+ '、'.join(old_counts)+'，结构补全后四整数恢复为'+ '、'.join(completed_counts)+'。下文同时列出更简单的原候选＋代数补全对照，不能将其收益笼统归给14数组联合评分。','',
           '## 测试对象与固定条件','',
           '对象为原C实现的59392字节 secret_key，含4×512个int8系数和14×512个binary64值。每次先扰动完整对象，再分别让各方法读取其规定的字段。public h保持完整、已知；通道概率和内存布局也视为已知。','',
           '基础数据是上一轮已生成的120把真实密钥。本轮在key0上做接口先导验证，再冻结参数，用key20–119的100把做三档常规测试；压力测试对其中key20–39的20把分别运行三档、三种情景。它们不是从未使用过的新密钥，本轮使用新的噪声种子51214003，未根据扩大测试结果调参。不同噪声档和生产实现使用相同底层均匀随机数，便于配对比较；不能把全部case数当作独立密钥数。','',
           '固定参数为最多20轮、阻尼0.5、6个显式尾数高位、整数取整高斯sigma=3.5。原联合方法使用全部64位评分；高48位对照只重排同一历史候选，不重新生成候选。增强方法的浮点评分使用高48位，保留全部整数位。数据生成和结果评价可以访问真值，decode_all与其恢复子函数仅接收受损观测、公钥和模型参数。','',
           '## 哪些关系真正进入了恢复','',
           '| 方法 | 推断与候选生成 | 后续补全与评分 |', '|---|---|---|',
           '| 原联合方法 | 原整数＋b10/b11的EC迭代 | 原64位通道评分 |',
           '| 原候选高48位 | 同一份原历史候选 | 只改浮点位评分范围，隔离数值差异影响 |',
           '| 直接副本 | 将b10/GSO_b10及b11/GSO_b11在位似然层融合 | 高48位评分 |',
           '| beta2增强 | 副本因子外，再加入beta2缩放关系的独立数值因子 | 高48位评分，允许浮点误差 |',
           '| 原候选＋代数补全 | 原方法的历史候选 | 公钥补全、int8范围、奇偶、环带筛选、NTRU重建；只按原整数/FFT观测评分 |',
           '| 完整结构流程 | 汇合原方法、副本和beta2的候选池 | 同样代数补全，并用4个整数和14数组的重展开对象评分 |','',
           '第二行GSO、第一行beta、sigma目前通过重展开候选的全对象似然进入最终评分；它们没有作为额外非线性因子加入EC迭代。不能把这一实现描述为14数组全部参与了联合软迭代。','',
           r'以下带帽量均在同一复频点上，令 \(D_1=|\widehat f|^2+|\widehat g|^2\)、\(r_0=1.32\)、\(S=r_0^2\,1.15^2q\)。由NTRU恒等式和正交化可推导', '',
           r'\[w_2=\frac q{D_1}(-\overline{\widehat g},\overline{\widehat f}),\quad D_2=\frac{q^2}{D_1},\quad \boxed{\beta_{20}=-\widehat g/q,\ \beta_{21}=\widehat f/q}.\]', '',
           '最后两个式子提供了额外的线性数值观测，也是本轮新增EC因子的依据。这些恒等式来自二维NTRU基底，数学上并非Antrag独有；Antrag的扩展实现实际保存对应缓存，使它们成为可用的存储冗余。直接GSO副本是字节相同，beta关系则只在浮点容差内成立。', '',
           '完整候选还必须满足', '',
           r'\[ fG-gF=q,\quad hf\equiv g\pmod q,\quad hF\equiv G\pmod q,\quad \sum f_j,\sum g_j\text{均为奇数},\]', '',
           r'\[q/1.15^2\le D_1\le q\,1.15^2,\qquad \beta_j=\overline{w_j}/D_j,\qquad \sigma_j^2=S/D_j-r_0^2.\]', '',
           '若已有正确f，中心化hf mod q就唯一给出小系数g。反向从g补f需要h可逆；120个h中117个可逆，不可逆编号为1、15、66，程序会跳过它们的反向补全。随后调用原native NTRU求解器重建F,G。因此此处完整F,G恢复主要是确定f,g后的重建，不是独立对受损F,G运行高斯解码。受损F,G参与完整对象候选评分。','',
           '## 三档常规实验，每档100把','',
           '| p01 / p10 | 原方法完整f,g | 高48位重排 | 副本 | beta2增强 | 原候选＋代数补全 | 完整结构流程 | 四整数全对 | 原对象逐字节相同 |',
           '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for s in main_result['summary']:
        m=s['methods'];n=s['keys']
        cells=[f"{m[k]['fg_exact']}/{n}" for k in ['joint64','joint48','copies','beta','public','structure']]
        lines.append('| 0.1% / '+f"{100*s['p10']:g}% | "+' | '.join(cells)+f" | {m['structure']['four_exact']}/{n} | {m['structure']['object_exact']}/{n} |")
    lines+=['','这里f,g全对要求1024个系数逐项相同；四整数全对要求2048个系数相同；对象全同还要求所有14数组的原64位存储相同。不能混用这些指标。','',
            '| p10 | 原方法系数正确率 | 副本系数正确率 | beta2系数正确率 | 完整结构成功率95%区间 |',
            '|---:|---:|---:|---:|---|']
    for s in main_result['summary']:
        m=s['methods'];ci=interval(m['structure']['four_exact'],s['keys'])
        lines.append(f"| {100*s['p10']:g}% | {100*m['joint64']['coefficient_accuracy']:.6f}% | {100*m['copies']['coefficient_accuracy']:.6f}% | {100*m['beta']['coefficient_accuracy']:.6f}% | [{100*ci[0]:.2f}%, {100*ci[1]:.2f}%] |")
    lines+=['','## 相关错误与独立浮点实现，每格20把','',
            '相关模型从对象起点按64字节分块：每块以概率rho=0.5共用一个均匀随机数U，否则各比特使用独立U；每位按其原值分别以p01或p10为阈值。每一位的两种方向边际概率保持不变，同原值两位的翻转相关系数为0.5。这是明确的合成相关模型，不是实测DRAM衰减模型。EC内部仍使用按位近似；最后全对象评分使用正确的块混合似然。','',
            '跨实现情景保持同一native整数基底，用独立NumPy FFT加twist、同频点排列以及GSO/beta/sigma公式生成缓存。解码变换及输出重展开始终使用原native C，不把生产实现标签传给候选生成器。这测的是缓存计算路径差异，并不覆盖未知NTRU求解器产生不同F,G的情况。','',
            '| 情景 | p10 | 原方法f,g | 副本f,g | beta2 f,g | 原候选＋代数补全 | 完整结构四整数 | native输出与目标对象逐字节相同 |',
            '|---|---:|---:|---:|---:|---:|---:|---:|']
    for s in stress['summary']:
        m=s['methods'];n=s['keys']
        lines.append(f"| {LABEL[s['scenario']]} | {100*s['p10']:g}% | {m['joint64']['fg_exact']}/{n} | {m['copies']['fg_exact']}/{n} | {m['beta']['fg_exact']}/{n} | {m['public']['four_exact']}/{n} | {m['structure']['four_exact']}/{n} | {m['structure']['object_exact']}/{n} |")
    num=bridge_info['alternate_cache_comparison_to_original']['numpy']
    lines+=['',f"120把对象的无噪数值审计中，NumPy与native共有{num['changed_double_words']}/{num['total_double_words']}个double字不同，最大绝对差为{num['maximum_absolute_difference']:.3g}。保留高48位后仍有{prefix['numpy_vs_native_different_prefix_words']['48']}个字的前缀不同，因此丢弃低16位并不保证所有字节关系完全一致，只是降低舍入差异的影响。",'',
            'NumPy情景下若四整数全对而对象全同为0，是因为输出按native算术重新计算了缓存。应据实际签名测试判断其功能，不能把它写成原NumPy对象逐字节恢复。','',
            '| 情景 | p10 | 全对象实测p01 | 全对象实测p10 |', '|---|---:|---:|---:|']
    for s in all_summary:
        lines.append(f"| {LABEL[s['scenario']]} | {100*s['p10']:g}% | {100*s['observed_p01']:.5f}% | {100*s['observed_p10']:.5f}% |")
    lines+=['','相关错误使单对象错误率波动变大。本实验没有按实测翻转比例重新缩放噪声，也没有丢弃低错误或高错误对象。','',
            '## 补充消融：只修正相关模型的最终评分','',
            '为检查结构收益是否只是来自原评分模型失配，事后增加一个不读取副本、beta、公钥的对照：重新生成冻结原EC的同一历史候选，仅按正确的块混合似然和原整数先验重排，浮点保留高48位。120个case的原输出与主压力测试逐项一致，候选数也一致；候选生成算法没有更新为块相关推断。','',
            '| 情景 | p10 | 原候选原评分 | 原候选正确相关评分 |', '|---|---:|---:|---:|']
    for s in rerank['summary']:
        lines.append(f"| {LABEL[s['scenario']]} | {100*s['p10']:g}% | {s['original64']['fg_exact']}/{s['keys']} | {s['reranked48_correlated']['fg_exact']}/{s['keys']} |")
    lines+=['','若正确评分也未恢复，不能推断信息不足；它仍然受制于原迭代有没有生成正确候选。本轮没有实现把整个块联合似然作为EC内部因子的完整算法。','',
            '## 成本与功能检查','',
            '| 原C独立错误p10 | 原方法平均轮数／秒每多项式 | 副本平均轮数／秒 | beta2平均轮数／秒 |',
            '|---:|---:|---:|---:|']
    for s in main_result['summary']:
        d=inference[('native_iid',s['setting'])]
        lines.append(f"| {100*s['p10']:g}% | "+' | '.join(f"{d[k]['mean_iterations']:.3f} / {d[k]['mean_seconds']:.3f}" for k in ['base','copies','beta'])+' |')
    lines+=['','耗时为共享机器上并行运行时的内部墙钟计时，受到资源竞争影响。副本可能减少轮数，beta2额外因子也会增加每轮代价；不因成功率相同而宣称额外约束免费。完整流程为消融而运行全部方法，其总用时不是最优化部署的运行时间。','',
            '| 批次 | 签名—验签成功 | 改消息后拒绝 | 超界签名拒绝 |', '|---|---:|---:|---:|']
    for label,sign in [('常规',sign_main),('压力',sign_stress)]:
        n=sign['attempted']
        lines.append(f"| {label} | {sign['verified']}/{n} | {sign['changed_message_rejected']}/{n} | {sign['oversized_signature_rejected']}/{n} |")
    lines+=['','功能测试对代数补全组与完整结构组的每个已接受对象分别执行原签名、验签，原实现的采样器未修改。验证器使用原公钥，签名输入只使用恢复输出；它不读取真值私钥。每个测试case的两个方法可能恢复同一把密钥，故签名测试次数不能当作独立密钥数。','',
            '## 归因边界和失败记录','']
    for label,au in [('常规',main_audit),('压力',stress_audit)]:
        for method,d in au['completion_counts'].items():
            lines.append(f"{label}／{METHOD[method]}：{d['rows']}个case中，约束后零候选{d['zero_valid_candidates']}个，单候选{d['single_valid_candidate']}个，多候选{d['multiple_valid_candidates']}个；奇偶拒绝{d['parity_rejections']}次，环带拒绝{d['band_rejections']}次。")
    lines+=['','若某个case只剩一个有效对象，全缓存评分没有改变选择，不能把成功率归因于第二行GSO、beta1或sigma评分。若原候选＋代数补全已成功，完整结构同样成功也不证明额外缓存提高了恢复率。必须按上表对照，尤其要报告三档非对称噪声下可能出现的成功率上限。','']
    failed=main_audit['failures']+stress_audit['failures']
    if failed:
        lines+=['| 情景 | p10 | key编号 | 方法 | f/g错误或状态 |','|---|---:|---:|---|---|']
        for x in failed:
            status='无输出' if x.get('no_output') else str(x['errors'])
            lines.append(f"| {LABEL[x['scenario']]} | {[1,5,10][x['setting']]}% | {x['key']} | {METHOD[x['method']]} | {status} |")
    else:lines+=['本轮所有表列方法在全部case的f,g上均成功；这不能证明它们总体成功率相同或保证更强噪声下成功。']
    lines+=['','## F,G原字节恢复的范围','',
            '无噪桥接审计显示：同一native求解器由f,g重建时，120/120的原F,G及完整缓存原样复现。可是x87求解器仅104/120得到同样四整数，另外16组依然满足同一NTRU方程和公钥；把这16个不同基底按native缓存展开后，16/16通过实际签名—验签。', '',
            '所以恢复f,g足以构造当前实现下可用的完整私钥，但不自动唯一确定所有实现曾经保存的原F,G。若目标是未知实现原内存基底的逐字节恢复，还需要对不同NTRU代表元建模并利用F,G残留消歧；这部分没有由当前NumPy缓存测试解决。','',
            '另做一个明确条件于f,g已正确恢复的补充实验：只针对16个存在分歧的key，分别让native和x87完整对象作为原件；恢复端仅枚举这两个已知求解器给出的候选。三档共96例，评分不接收原件标签。','',
            '| p10 | 条件案例 | 仅F,G整数选回原基底 | 仅b20/b21高48位 | 全对象评分 |', '|---:|---:|---:|---:|---:|']
    for s in conditional['summary']:
        if s['producer']!='combined':continue
        m=s['methods'];n=s['cases']
        lines.append(f"| {100*s['p10']:g}% | {n} | {m['FG_integer']['FG_exact']}/{n} | {m['b20_b21_prefix48']['FG_exact']}/{n} | {m['full_object_prefix48']['FG_exact']}/{n} |")
    lines+=['','该条件实验不能计入主恢复成功率。两候选相距很远：每对有890–940个不同F/G整数系数，位距离2165–2592；所以结果只证明这两个具体候选在所测噪声下可区分，不能外推为任意近邻代表元或任意未知求解器均可恢复。选对候选也选对了它对应的编译路径对象，本条件实验的96例对象字节恢复计数同样全部成功。','',
            '从结构上说，给第二行加上第一行的倍数不改变GSO第二行；GSO、beta、sigma在精确数学中均由f,g决定，不能一般地辨别第二行代表元。原F,G残留及b20/b21直接包含该代表元的信息。全对象评分包含这两类信息，因而其成功不能证明GSO/beta/sigma额外解决了代表元识别。','',
            '## 复现','',
            '复现命令针对Linux x86-64环境，依赖Python的numpy、scipy、threadpoolctl和C编译器。实测Python包版本锁定于requirements.txt。数据已保存；无需重新随机生成密钥。当前实验生产端的真实基底和原缓存见data/real_keys.npz，seed_material.npy及生成校验记录一并保存；key_generation目录另附原始生成适配器、源码和种子。核心源文件与上游核对信息见source_provenance.json。','',
            '```bash','python3 -m pip install -r requirements.txt','python3 build_bridge.py','python3 run_structure.py --keys 100 --start-key 20 --scenario native_iid --workers 4 --prefix structure_main',
            'python3 run_structure.py --keys 20 --start-key 20 --scenario stress --workers 3 --prefix structure_stress',
            'python3 sign_check.py --results structure_main_results.json --output structure_main_sign_check.json',
            'python3 sign_check.py --results structure_stress_results.json --output structure_stress_sign_check.json',
            'python3 rerank_correlated.py --workers 2',
            'python3 conditional_fg_variants.py',
            'python3 summarize_structure.py','```','',
            'protocol_frozen.json保存正式实验前冻结的算法哈希；final_audit.json独立重算所有输出系数及对象比较；结果JSON保存每条输出、观测噪声统计、候选数量和推断成本。THEORY_NOTES.md给出全部数学推导及尚未实现的可选sigma软因子。CHANNEL_MODEL.md给出相关模型与正确似然公式。']
    report=ROOT/'antrag_structure_three_rates.md';report.write_text('\n'.join(lines)+'\n')
    files=sorted(p for p in ROOT.rglob('*') if p.is_file() and '__pycache__' not in p.parts
                 and p.suffix in {'.py','.c','.h','.json','.md','.npz','.npy','.txt'}
                 and p.name not in {'alternate_caches.npz','manifest_sha256.json'})
    manifest={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    path=ROOT/'manifest_sha256.json';path.write_text(json.dumps(manifest,indent=2))
    with zipfile.ZipFile(ROOT/'antrag_structure_three_rates_repro.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for p in files+[path]:archive.write(p,Path(ROOT.name)/p.relative_to(ROOT))
    print(json.dumps({'cases':len(all_rows),'main_summary':main_result['summary'],'stress_summary':stress['summary'],
                      'sign_main':audit['sign_main'],'sign_stress':audit['sign_stress'],
                      'report':str(report),'zip_bytes':(ROOT/'antrag_structure_three_rates_repro.zip').stat().st_size},indent=2))


if __name__=='__main__':main()
