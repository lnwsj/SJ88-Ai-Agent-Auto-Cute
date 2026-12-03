"""Build the offline Thai reading copy directly from the Markdown used by the project skill."""
import html
import os
from pathlib import Path
from urllib.parse import quote

import markdown
from bs4 import BeautifulSoup

root = Path(__file__).resolve().parents[4]
base = root / '.agents/skills/sj88-chat-reels'
docs = root / 'docs'
out = docs / 'CHAT_REELS_LUNA.html'
files = {
    'install': base / 'references/installation.md',
    'start': base / 'SKILL.md',
    'runbook': base / 'references/runbook.md',
    'directing': base / 'references/directing.md',
    'verification': base / 'references/verification.md',
}
labels = {
    'install': 'ติดตั้งและลองเรียกจาก ZIP',
    'start': 'เลือกงานตามคำสั่ง',
    'runbook': 'ลงมือทำใน PowerShell',
    'directing': 'เขียนบทและกำกับภาพ',
    'verification': 'ตรวจและแก้ก่อนส่ง',
    'example': 'ตัวอย่าง content.json ทั้งไฟล์',
}
linked = {path.resolve(): key for key, path in files.items()}
sample = base / 'references/example.content.json'
linked[sample.resolve()] = 'example'


def convert(section_id, path):
    text = path.read_text(encoding='utf8')
    if text.startswith('---'):
        text = text.split('---', 2)[2]
    markup = markdown.markdown(text, extensions=['tables', 'fenced_code', 'sane_lists'])
    soup = BeautifulSoup(markup, 'html.parser')
    for link in soup.select('a[href]'):
        href = link['href']
        if href.startswith(('#', 'https:', 'http:')):
            continue
        target = (path.parent / href).resolve()
        if target in linked:
            link['href'] = '#' + linked[target]
        else:
            relative = Path(os.path.relpath(target, docs)).as_posix()
            link['href'] = quote(relative, safe='/')
    for index, heading in enumerate(soup.select('h2,h3'), 1):
        heading['id'] = f'{section_id}-{index}'
    for table in soup.find_all('table'):
        table.wrap(soup.new_tag('div', attrs={'class': 'scroll'}))
    return f'<section id="{section_id}">{soup}</section>'


sections = ''.join(convert(key, path) for key, path in files.items())
example = html.escape(sample.read_text(encoding='utf8'))
sections += (
    '<section id="example"><h1>ตัวอย่าง content.json ทั้งไฟล์</h1>'
    '<p>ตัวอย่างจากไฟล์บีบชีสดิปในชุด dip2 ใช้เทียบรูปแบบช่องข้อมูลเมื่อเขียนงานใหม่</p>'
    f'<pre><code>{example}</code></pre></section>'
)
nav = ''.join(f'<a href="#{key}">{label}</a>' for key, label in labels.items())
page='''<!doctype html><html lang="th"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>คู่มือตัด Reels ผ่านแชท · SJ88</title><style>
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:18px}body{margin:0;background:#fbfaf6;color:#202a23;font:16px/1.7 "Noto Sans Thai","Leelawadee UI",Tahoma,sans-serif}header{background:#243d33;color:#fff;padding:34px max(24px,calc((100vw - 1160px)/2))}header h1{font-size:clamp(27px,3.7vw,44px);margin:0}header p{margin:5px 0 0;color:#e4eee2}.layout{max-width:1200px;margin:auto;padding:28px 20px 80px;display:grid;grid-template-columns:220px minmax(0,1fr);gap:42px}nav{position:sticky;top:18px;align-self:start;background:#f0eee6;padding:12px 16px;border-radius:8px}nav a{display:block;padding:7px 0}a{color:#22593e;text-underline-offset:3px}main{min-width:0}section{border-bottom:2px solid #cbd7c6;padding-bottom:33px;margin-bottom:36px}h1,h2,h3{line-height:1.4;color:#263d30}header h1{color:white}section h1{font-size:29px}h2{font-size:21px;margin-top:32px}h3{font-size:18px}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:440px}td,th{vertical-align:top;text-align:left;padding:9px 12px;border:1px solid #d7dcd1}th{background:#e6eadb}pre{max-width:100%;overflow:auto;border:1px solid #d5d6c6;background:#f0efe7;padding:14px;border-radius:6px;line-height:1.5}code{font:0.91em/1.55 Consolas,"Leelawadee UI",monospace;overflow-wrap:anywhere}pre code{overflow-wrap:normal}blockquote{margin:15px 0;padding:2px 15px;border-left:4px solid #467451;background:#eef3e7}li{margin:.32em 0}@media(max-width:770px){.layout{display:block;padding:18px 14px}nav{position:static;margin-bottom:24px;display:flex;flex-wrap:wrap;gap:0 16px}header{padding:24px 15px}table{font-size:14px}}@media print{nav{display:none}.layout{display:block}pre{white-space:pre-wrap}header{background:white;color:black}header h1,header p{color:black}body{font-size:12px}h2{break-after:avoid}}</style>
<header><h1>คู่มือตัด Reels ผ่านแชท</h1><p>สั่งงานด้วยพาธเดียว ตั้งแต่ขอดูบท ไปจนถึงเปิดไฟล์ MP4 ที่ส่งมอบ</p></header><div class="layout"><nav aria-label="สารบัญ">'''+nav+'</nav><main>'+sections+'</main></div></html>'
out.write_bytes(page.encode('utf-8'))
print(out, 'sections',len(labels),'bytes',out.stat().st_size)
