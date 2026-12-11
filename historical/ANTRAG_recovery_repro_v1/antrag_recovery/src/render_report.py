#!/usr/bin/env python3
"""Optional PDF export: Pandoc + a local KaTeX installation + Chromium."""
from pathlib import Path
import argparse, subprocess, json
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser();p.add_argument('--katex-dir',type=Path,required=True)
    p.add_argument('--chromium');a=p.parse_args()
    dist=a.katex_dir.resolve(); assert (dist/'katex.min.js').is_file()
    html=ROOT/'rendered_report.html'
    subprocess.run(['pandoc',str(ROOT/'REPORT_zh.md'),'--standalone','--toc','--toc-depth=2',
      '--katex='+dist.as_uri()+'/', '--css=report.css','-o',str(html)],check=True,cwd=ROOT)
    with sync_playwright() as p:
        options=dict(headless=True,args=['--no-sandbox','--allow-file-access-from-files'])
        if a.chromium: options['executable_path']=a.chromium
        browser=p.chromium.launch(**options)
        page=browser.new_page(viewport={'width':1050,'height':1400},device_scale_factor=1)
        page.goto(html.as_uri(),wait_until='networkidle');page.evaluate('document.fonts.ready')
        page.wait_for_function("document.querySelectorAll('.katex').length > 50")
        counts=page.evaluate("({math:document.querySelectorAll('.math').length,katex:document.querySelectorAll('.katex').length,errors:document.querySelectorAll('.katex-error').length})")
        assert counts['errors']==0 and counts['math']==counts['katex'],counts
        page.pdf(path=str(ROOT/'ANTRAG_recovery_report_v1.pdf'),format='A4',print_background=True,
          display_header_footer=True,header_template='<span></span>',
          footer_template='<div style="font-size:8px;color:#62748a;width:100%;text-align:center">ANT-RAG · reproducible research v1 · <span class="pageNumber"></span> / <span class="totalPages"></span></div>',
          margin={'top':'16mm','bottom':'17mm','left':'16mm','right':'16mm'},prefer_css_page_size=True)
        print(json.dumps(counts));browser.close()
if __name__=='__main__':main()
