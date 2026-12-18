import json
import os
import sys
from urllib.request import urlopen
from agent import post
from storage import C,uid,db

URL='http://localhost:8000'


def health():
    for name,url in [('app',URL),('domain','http://domain:8001')]:
        with urlopen(url,timeout=5) as r:
            status=json.load(r)
            print(name,status)
            assert status['chunks']>0,'run make seed'
    with db() as d:
        assert d.execute("select count(*) from docs where vec <> '{}'").fetchone()[0]>0
        print('PostgreSQL + vectors OK')
    import provider
    if os.getenv('ALLOW_PAID') !='approved':
        print('LLM disabled. No external request.')
        return
    provider.settings([{'content':''}]*2,{'max_tokens':1})
    print('Remote LLM configuration checked offline. No inference request.')


def price(tr):
    return 'USD —' if tr.get('usd') is None else f"USD {tr['usd']:.8f}"


def cli(u,s,op,*args):
    token=os.environ[u.upper()]
    if op=='traces':
        with post(URL+'/traces',{},token,10) as r:
            for rid,state,tr in json.load(r):
                if args and args[0]==rid: print(json.dumps(tr,indent=2,ensure_ascii=False))
                elif not args:
                    print(rid,state,price(tr),tr.get('config'),tr.get('seconds'),[x['name'] for x in tr.get('tools',[])],tr.get('answer','')[:60])
        return
    b=dict(operation=op,session=s,idempotency_key=os.getenv('KEY') or uid())
    if op=='message': b['text']=' '.join(args)
    elif op=='confirm_proposal': b['proposal']=args[0]
    else:
        b['memory_key']=args[0]
        if op!='delete_memory': b['value']=' '.join(args[1:])
    with post(URL+'/chat',b,token,135) as r:
        if r.headers.get_content_type()=='application/json':
            result=json.load(r)
            print(result['answer'],price(result))
            return
        for line in r:
            if line.startswith(b'event: '): event=line.split()[1]
            if line.startswith(b'data: '):
                data=json.loads(line[6:])
                if event==b'text': print(data,end='',flush=True)
                elif event==b'end': print('\n',data['id'],data['state'],data.get('reason',''),data['config'],price(data))


if __name__=='__main__':
    if sys.argv[1]=='health': health()
    else: cli(*sys.argv[1:])
