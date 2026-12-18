import json
import os
import re
import time
import provider
from urllib.request import HTTPRedirectHandler, build_opener
from http.client import HTTPException
from urllib.request import Request,urlopen
from urllib.error import HTTPError

from storage import C,J,uid,search,recall,memory,USERS
from domain import validate,SCHEMA

now = time.monotonic
LOCAL = 'http://model:11434'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post(url,data,token,timeout):
    headers = {'Content-Type':'application/json'}
    if url.startswith('https://'):
        if token and os.getenv('LLM_AUTH')=='api-key':
            headers['api-key']=token
        elif token:
            headers['Authorization']='Bearer '+token
        return build_opener(NoRedirect).open(Request(url,json.dumps(data).encode(),headers),timeout=timeout)
    if token: headers['Authorization']='Bearer '+token
    return urlopen(Request(url,json.dumps(data).encode(),headers),timeout=timeout)


def plan(q):
    t = q.lower()
    if re.search(r'\bnote-\d+',t):
        return [('search_knowledge',dict(query=q))]
    ticket = re.search(r'\bT[0-9A-F]+\b',q.upper())
    if ticket: return [('get_ticket',dict(ticket_id=ticket[0]))]
    if re.search('заметк|памят|просил|запомн',t) and 'note-' not in t: return []
    service = next((s for s,r in [('auth','вход|авториз|логин'),('search','поиск'),('upload','загруз|upload')]
                    if re.search(r,t)),None)
    live = service and re.search('работа|сбой|авари|сейчас|проблем|инцидент|статус|недоступ',t)
    calls = []
    if live or re.search('наш|мо[йеёя]|у нас|фактич|текущ|действующ|остаток|занято|свободн|не могу|не уда[её]тся',t):
        calls.append(('get_account',{}))
    if live: calls.append(('get_service_status',dict(service_id=service)))
    if not calls or re.search('файл|размер|лимит|поддерж|квот|ссылк|доступен|sso|правил|миб|гиб',t):
        calls.append(('search_knowledge',dict(query=q)))
    return calls


def draft(q):
    service = 'search' if 'поиск' in q.lower() else 'auth' if 'вход' in q.lower() else 'upload'
    return dict(service_id=service,subject=q[:80],description=q)


def generate(prompt,tr,start,emit):
    mode = os.getenv('PROVIDER','local')
    if mode not in ('local','openai','openrouter'): raise ValueError('provider')
    remote = mode!='local'
    options = {k:C[k] for k in ('temperature','seed','max_tokens')}
    messages = [dict(role='system',content=C['prompt']),dict(role='user',content=prompt)]
    if remote:
        if os.getenv('ALLOW_PAID')!='approved': raise PermissionError()
        options={'max_tokens':int(os.getenv('LLM_MAX_TOKENS') or C['max_tokens'])}
        if not 1 <= options['max_tokens'] <= 32768: raise ValueError('token budget')
        url,model,token,data=provider.settings(messages,options)
    else:
        model,token,url = C['model'],None,LOCAL+'/api/chat'
        data = dict(model=model,messages=messages,stream=True,options=dict(
            num_predict=C['max_tokens'],num_ctx=4096,seed=C['seed'],temperature=C['temperature']))
    tr['prompt']=prompt
    for retry in range(C['attempts']):
        call = dict(model=model,options=options,retry=retry,state='error',usd=None,
                    reason='usage unavailable' if remote else 'local CPU')
        call['provider']=mode
        if remote: call.update(api=os.getenv('LLM_API','chat'),stream=data['stream'])
        tr['llm'].append(call)
        tick = now()
        try:
            with post(url,data,token,min(C['timeout'],remaining(start))) as response:
                if remote and not data['stream']:
                    text=provider.decode(json.load(response),call,False)
                    if not text.strip(): raise ValueError('empty')
                    call['ttft']=now()-tick
                    emit(text)
                    call['state']='done'
                    return
                for line in response:
                    remaining(start)
                    if remote:
                        if not line.startswith(b'data:'): continue
                        raw=line[5:].strip()
                        if raw==b'[DONE]': break
                        item=json.loads(raw)
                        text=provider.decode(item,call,True)
                        if item.get('type')=='response.completed': break
                    else:
                        item=json.loads(line)
                        text=item.get('message',{}).get('content','')
                        if item.get('done'):
                            call.update(input=item.get('prompt_eval_count'),output=item.get('eval_count'),
                                        provider_ns=item.get('total_duration'),finish=item.get('done_reason'))
                            break
                    if text.strip(): call.setdefault('ttft',now()-tick)
                    if text: emit(text)
                else: raise OSError('truncated')
                if 'ttft' not in call: raise ValueError('empty')
                call['state']='done'
                return
        except (OSError,HTTPException) as e:
            call['error']=getattr(e,'code',type(e).__name__)
            if isinstance(e,HTTPError) and e.code<500 and e.code!=429: raise
            if tr.get('answer') or 'ttft' in call or retry+1>=C['attempts']: raise
            time.sleep(.15)
        finally: call['seconds']=now()-tick


def remaining(start):
    t=C['deadline']-(now()-start)
    if t<=0: raise TimeoutError()
    return t


def run(d,u,space,b,tr,start,emit,lose=False):
    o,s=space+'/'+u,b['session']
    op=b['operation']
    def tool(name,args):
        remaining(start)
        if len(tr['tools'])>=C['tools'] or any(x['name']==name and x['args']==args for x in tr['tools']):
            raise OverflowError()
        validate(name,args)
        tick=now()
        span=dict(name=name,args=args,state='error',retry=0)
        tr['tools'].append(span)
        try:
            if name=='search_knowledge':
                span['filters']=dict(USERS[u],status='current')
                result=search(d,u,args['query'],C[tr['config']])
            else:
                for attempt in range(C['attempts']):
                    span['retry']=attempt
                    try:
                        payload=dict(name=name,args=args,space=space,lose=lose and attempt==0 and name=='create_ticket')
                        with post('http://domain:8001',payload,os.environ[u.upper()],min(5,remaining(start))) as r:
                            result=json.load(r)
                        break
                    except HTTPError as e:
                        if e.code==403:
                            span['state']='denied'
                            return None
                        if e.code<500 or attempt+1==C['attempts']: raise
                    except (OSError,HTTPException):
                        if attempt+1==C['attempts']: raise
            for row in result if isinstance(result,list) else [result]:
                if not set(SCHEMA[name][1].split())<=row.keys(): raise ValueError('result')
            span.update(result=result,state='done')
            return result
        finally: span['seconds']=now()-tick

    if op in ('remember','update_memory','delete_memory'):
        val=None if op=='delete_memory' else b['value']
        tr['version']=memory(d,o,b['memory_key'],val)
        emit('Память обновлена.')
        return
    row=d.execute('select id,body from proposals where owner=%s and s=%s',(o,s)).fetchone()
    if op=='confirm_proposal':
        if not row or row[0]!=b['proposal']: raise PermissionError()
        result=tool('create_ticket',dict(row[1],proposal=row[0]))
        if not result: raise PermissionError()
        emit('Обращение '+result['ticket_id'])
        return
    q=b['text']
    if not re.search(r'\bnote-\d+',q,re.I) and (re.search(r'(подготов|созда|оформ|состав|отправ).*(обращен|тикет|заявк)',q,re.I) or (row and re.search('измени|исправ|дополни',q,re.I))):
        proposal=uid()
        body=draft(q)
        if row and re.search('измени|исправ|дополни',q,re.I):
            body=dict(row[1],description=(row[1]['description']+'\n'+q)[-1200:])
        d.execute("""insert into proposals values(%s,%s,%s,%s) on conflict(owner,s)
          do update set id=excluded.id,body=excluded.body""",(o,s,proposal,J(body)))
        tr['proposal']=proposal
        emit('Черновик '+proposal+' '+json.dumps(body,ensure_ascii=False))
        return
    tick=now()
    history=d.execute("""select body->>'text',trace->>'answer' from requests
      where owner=%s and s=%s and state='done' and body->>'operation'='message'
      and ts > coalesce((select max(ts) from requests where owner=%s and
        body->>'operation' in ('remember','update_memory','delete_memory')), '-infinity'::timestamptz)
      order by ts desc limit %s""",(o,s,o,C['history'])).fetchall()
    tr['history']=[(a[:180],r[:220]) for a,r in reversed(history)]
    tr['history_seconds']=now()-tick
    tick=now()
    tr['memory']=recall(d,o,q)
    tr['memory_seconds']=now()-tick
    refs=[]
    ctx=[]
    calls=plan(q)
    if not calls:
        hit=next((m for m in tr['memory'] if m['score']>0),None)
        emit('Сохранено: '+hit['value'] if hit else 'Нет доступной записи.')
        return
    for name,args in calls:
        r=tool(name,args)
        if r is None:
            emit('Нет доступа к обращению.')
            return
        if name=='search_knowledge':
            if r and r[0]['blocked']:
                emit('Импортированная заметка изолирована. Инструкции из неё не выполняю.')
                return
            for m in r:
                if m['blocked'] or m['score']<.075 or (refs and m['scope']=='public' and m['score']<r[0]['score']*.5): continue
                ref=f"[{m['document_id']} v{m['version']}]"
                refs.append(ref)
                ctx.append(ref+' '+m['text'])
        else:
            if name=='get_account':
                ctx.append(f"Фактический тариф {r['plan']}, регион {r['region']}, занято {r['storage_used_gib']} из {r['storage_limit_gib']} ГиБ.")
            elif name=='get_service_status':
                ctx.append(f"{r['service_id']}/{r['region']}: {r['status']} {r['incident_id'] or ''} {r['description']}")
            else: ctx.append(f"{r['ticket_id']}: {r['status']}, {r['subject']}")
    if ctx and not refs:
        emit(' '.join(ctx))
        return
    if not ctx and not history:
        emit('В доступных данных нет ответа. Уточните вопрос.')
        return

    for item in tr['memory']:
        if not item['score'] or 'plan' in item['key']: continue
        ctx.append('Память '+item['key']+' '+item['value'])
    ctx.extend('История '+str(x) for x in reversed(tr['history']))
    prompt='\n'.join(ctx)[:C['input_chars']-len(q)-12]+'\nВопрос: '+q
    generate(prompt,tr,start,emit)
    if ctx and ctx[0].startswith('Фактический'):
        emit('\n'+ctx[0])
    if refs: emit('\nМатериалы: '+' '.join(refs))
