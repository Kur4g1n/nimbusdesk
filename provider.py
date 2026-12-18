"""OpenAI-compatible text generation settings and wire formats."""
import json
import os
import math
from urllib.parse import urlsplit

get = os.getenv


def settings(messages, options):
    api = get('LLM_API','chat')
    base = get('LLM_BASE_URL')
    if not base and get('PROVIDER')=='openai': raise ValueError('LLM_BASE_URL required')
    base = base or 'https://openrouter.ai/api/v1'
    path = get('LLM_PATH') or {'chat':'chat/completions','responses':'responses'}[api]
    url = base.rstrip('/')+'/'+path.lstrip('/')
    parts = urlsplit(url)
    if not parts.hostname or parts.username or parts.password or parts.scheme!='https':
        raise ValueError('HTTPS endpoint required')
    model = get('LLM_MODEL') or get('ROUTER_MODEL')
    auth = get('LLM_AUTH','bearer')
    token = get('LLM_API_KEY') or get('OPENROUTER_API_KEY')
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
        call.update(input=a,output=b,reason='prices unavailable')
        if a is not None and b is not None and get('USD_INPUT') and get('USD_OUTPUT'):
            rates = [float(get('USD_'+k)) for k in ('INPUT','OUTPUT')]
            if all(math.isfinite(x) and x>=0 for x in rates):
                call.update(usd=(a*rates[0]+b*rates[1])/1e6,reason='estimated USD')
    if get('LLM_API','chat')=='responses':
        if not stream:
            return ''.join(p['text'] for o in item.get('output',[]) for p in o.get('content',[])
                           if p.get('type')=='output_text')
        return item.get('delta','') if item.get('type')=='response.output_text.delta' else ''
    choice = (item.get('choices') or [{}])[0]
    return choice.get('delta' if stream else 'message',{}).get('content') or ''
