"""OpenAI-compatible text generation settings and wire formats."""
import json
import math
import os
from urllib.parse import urlsplit

get = os.getenv


def billing():
    currency = get('LLM_CURRENCY') or 'USD'
    rate = float(get('USD_RUB_RATE')) if get('USD_RUB_RATE') else None
    if currency not in ('RUB','USD') or (rate is not None and (not math.isfinite(rate) or rate <= 0)):
        raise ValueError('Expected RUB or USD and a positive optional USD_RUB_RATE')
    return currency, rate


def settings(messages, options):
    billing()
    api = get('LLM_API','chat')
    base = get('LLM_BASE_URL')
    if not base: raise ValueError('LLM_BASE_URL required')
    path = get('LLM_PATH') or {'chat':'chat/completions','responses':'responses'}[api]
    url = base.rstrip('/')+'/'+path.lstrip('/')
    parts = urlsplit(url)
    if not parts.hostname or parts.username or parts.password or parts.scheme!='https':
        raise ValueError('HTTPS endpoint required')
    model = get('LLM_MODEL')
    auth = get('LLM_AUTH','bearer')
    token = get('LLM_API_KEY')
    if not model or auth not in ('bearer','api-key','none') or (auth!='none' and not token):
        raise ValueError('invalid LLM model or authentication')
    stream = get('LLM_STREAM','true')
    if stream not in ('true','false') or api not in ('chat','responses'):
        raise ValueError('invalid LLM format')
    payload = json.loads(get('LLM_EXTRA_JSON') or '{}')
    if not isinstance(payload,dict) or set(payload) & {'n','max_tokens','max_completion_tokens','max_output_tokens','tools','store'}:
        raise ValueError('invalid LLM options')
    limit = get('LLM_TOKEN_FIELD') or ('max_tokens' if api=='chat' else 'max_output_tokens')
    if limit not in ('max_tokens','max_completion_tokens','max_output_tokens'):
        raise ValueError('invalid output limit')
    payload.update(model=model,stream=stream=='true')
    payload[limit] = options['max_tokens']
    if api=='chat':
        payload['messages']=messages
    else:
        payload.update(instructions=messages[0]['content'],input=messages[1]['content'],store=False)
    return url, model, token if auth!='none' else None, payload


def decode(item,call,stream):
    if 'error' in item or item.get('type') in ('error','response.failed','response.incomplete'):
        raise ValueError('provider error')
    response = item.get('response') or item
    usage = response.get('usage')
    if usage:
        a,b = usage.get('prompt_tokens',usage.get('input_tokens')),usage.get('completion_tokens',usage.get('output_tokens'))
        call.update(input=a,output=b)
        if usage.get('cost') is not None:
            currency,rate = billing()
            cost = float(usage['cost'])
            if math.isfinite(cost) and cost >= 0:
                call.update(cost=cost,currency=currency,reason='provider usage')
                if rate:
                    call['usd_rub_rate'] = rate
                    call['converted'] = (dict(currency='USD',cost=cost/rate) if currency=='RUB'
                                         else dict(currency='RUB',cost=cost*rate))
    if get('LLM_API','chat')=='responses':
        if not stream:
            return ''.join(p['text'] for o in item.get('output',[]) for p in o.get('content',[])
                           if p.get('type')=='output_text')
        return item.get('delta','') if item.get('type')=='response.output_text.delta' else ''
    choice = (item.get('choices') or [{}])[0]
    return choice.get('delta' if stream else 'message',{}).get('content') or ''
