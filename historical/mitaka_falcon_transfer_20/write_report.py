from pathlib import Path
import json,csv
ROOT=Path(__file__).resolve().parent
def make_report():
    main=json.loads((ROOT/'results_evaluation.json').read_text())
    extra=json.loads((ROOT/'results_copies_evaluation.json').read_text())
    summaries=main['summary']+extra['summary'];rows=main['rows']+extra['rows']
    assert len(main['rows'])==240 and len(extra['rows'])==120
    assert all(s['completed']==20 for s in summaries)
    assert all(r['functional_verified'] and r['exact_fg'] for r in rows if r['status']=='accepted')
    labels={'integer_fft':'整数表示＋基础FFT','fft_only':'仅基础FFT',
            'integer_fft_copies':'整数表示＋基础FFT＋第一行GSO副本','fft_only_copies':'仅基础FFT＋第一行GSO副本'}
    index={(s['scheme'],s['mode'],s['p10']):s for s in summaries}
    keys=[('falcon','integer_fft'),('falcon','fft_only'),('mitaka','integer_fft'),
          ('mitaka','fft_only'),('mitaka','integer_fft_copies'),('mitaka','fft_only_copies')]
    table=['| 方案 | 实际消费的观测 | p10=1% | p10=5% | p10=10% |','|---|---|---:|---:|---:|']
    for scheme,mode in keys:
        table.append('| '+scheme.capitalize()+'-512 | '+labels[mode]+' | '+' | '.join(f"{index[scheme,mode,p]['exact_fg']}/20" for p in [.01,.05,.1])+' |')
    time_table=['| 方案与观测 | p10 | 完整恢复 | 平均秒数（包含失败） | 停止轮数中位数 |','|---|---:|---:|---:|---:|']
    for scheme,mode in keys:
        for p in [.01,.05,.1]:
            s=index[scheme,mode,p]
            time_table.append(f"| {scheme}，{labels[mode]} | {p:.0%} | {s['exact_fg']}/20 | {s['mean_seconds']:.3f} | {s['median_stop_round']:g} |")
    counts={'decoder_trials':len(rows),'accepted':sum(r['status']=='accepted' for r in rows),
            'exact_fg':sum(r['exact_fg'] for r in rows),'exact_four':sum(r['exact_four'] for r in rows),
            'exact_expanded':sum(r['exact_expanded'] for r in rows),'false_accept':sum(r['status']=='accepted' and not r['exact_fg'] for r in rows)}
    text=(ROOT/'report_template.md').read_text()
    text=text.replace('__RESULT_TABLE__','\n'.join(table)).replace('__TIME_TABLE__','\n'.join(time_table))
    text=text.replace('__COUNTS__','~~~json\n'+json.dumps(counts,indent=2)+'\n~~~')
    (ROOT/'Mitaka_Falcon_storage_transfer_v1.md').write_text(text.strip()+'\n')
    with (ROOT/'summary.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(summaries[0]));writer.writeheader();writer.writerows(summaries)
    (ROOT/'final_summary.json').write_text(json.dumps({'counts':counts,'summary':summaries},indent=2))
    print(json.dumps(counts))
if __name__=='__main__':make_report()
