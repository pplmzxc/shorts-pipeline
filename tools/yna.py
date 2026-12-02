import re,html,subprocess,sys
def get(i):
    s=subprocess.run(['curl','-s','-m','15','-A','Mozilla/5.0',f'https://www.yna.co.kr/view/{i}'],capture_output=True,text=True).stdout
    t=re.search(r'<h1[^>]*>(.*?)</h1>',s,re.S)
    k=s.find('story-news article'); seg=s[k:k+60000]
    ps=[html.unescape(re.sub(r'<[^>]+>','',p)).strip() for p in re.findall(r'<p[^>]*>(.*?)</p>',seg,re.S)]
    ps=[p for p in ps if len(p)>15 and '저작권' not in p and '무단' not in p]
    d=re.search(r'"datePublished"\s*:\s*"([^"]+)"',s)
    return (html.unescape(re.sub('<[^>]+>','',t.group(1))).strip() if t else ''), (d.group(1) if d else ''), ps
if __name__=='__main__':
    for i in sys.argv[1:]:
        t,d,ps=get(i); print('=====',i,d,t); print('\n'.join(ps)[:2200])
