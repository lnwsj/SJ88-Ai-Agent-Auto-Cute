"""Check the local reading copy, code samples, internal anchors and two real browser viewport sizes."""
from pathlib import Path
import json,re,sys
from urllib.parse import unquote
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import yaml
R=Path(__file__).resolve().parent;ROOT=R.parents[2];skill=ROOT/'.agents/skills/sj88-chat-reels'
pagefile=ROOT/'docs/CHAT_REELS_LUNA.html'
doc=BeautifulSoup(pagefile.read_bytes(),'html.parser');missing=[]
for a in doc.select('a[href]'):
    href=a['href']
    if href.startswith('#'):
        if not doc.find(id=href[1:]):missing.append(href)
    elif not (pagefile.parent/unquote(href)).exists():missing.append(href)
assert not missing,missing
for reference in [skill/'SKILL.md',*skill.glob('references/*.md')]:
    for target in re.findall(r'\[[^\]]*\]\(([^)\s]+)\)',reference.read_text(encoding='utf8')):
        if not target.startswith(('http','#')):assert (reference.parent/target).exists(),(reference,target)
front=yaml.safe_load((skill/'SKILL.md').read_text(encoding='utf8').split('---',2)[1])
ui=yaml.safe_load((skill/'agents/openai.yaml').read_text(encoding='utf8'))['interface']
assert front['name']==skill.name and '$'+skill.name in ui['default_prompt'] and 25<=len(ui['short_description'])<=64
cases=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True)
    for label,width,height in [('desktop',1280,850),('mobile',390,844)]:
        page=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=1)
        page.route(re.compile('^https?://'),lambda route:route.abort())
        page.goto(pagefile.as_uri(),wait_until='load')
        values=page.evaluate('''()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,sections:document.querySelectorAll("main section").length,tables:document.querySelectorAll("table").length,samples:document.querySelectorAll("pre code").length})''')
        assert values['width']==width and values['scroll']<=width+1 and values['sections']==5 and values['samples']>=10,values
        path=R/'handbook'/(label+'.png');path.parent.mkdir(exist_ok=True);page.screenshot(path=str(path))
        for link in ['runbook','directing','verification','example']:
            page.locator('nav a[href="#'+link+'"]').click()
            page.wait_for_function('s=>location.hash==="#"+s',arg=link)
        cases.append(dict(view=label,**values));page.close()
    browser.close()
(R/'logs'/'handbook.json').write_text(json.dumps({'parsed_skill':front['name'],'anchors_and_local_links':'ok','cases':cases},indent=2),encoding='utf8')
print('HANDBOOK PASS',cases)
