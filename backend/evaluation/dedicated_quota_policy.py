"""Execution-only free-tier safeguards; no provider client is created on import."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import time

import httpx
from app.services.okf_dedicated_cache import DispatchFailure, GeminiDedicatedTransport, retry_delay


class PolicyStop(Exception):
    pass


def classify_quota(error):
    """Inspect only structured quota identifiers, never log provider error text."""
    identifiers=[];retry=0
    def walk(value):
        nonlocal retry
        if isinstance(value,dict):
            for key,item in value.items():
                normalized=re.sub('[^a-z]','',key.casefold())
                if normalized in ('quotaid','quotalimit','quotametric','quotalimitid','quotalimitname') and isinstance(item,str):
                    identifiers.append(re.sub('[^a-z0-9]','',item.casefold()))
                if normalized=='retrydelay':
                    if isinstance(item,str) and re.fullmatch(r'\d+(?:\.\d+)?s',item):retry=max(retry,float(item[:-1]))
                    elif isinstance(item,dict):
                        try:retry=max(retry,float(item.get('seconds',0))+float(item.get('nanos',0))/1e9)
                        except (ValueError,TypeError):retry=math.inf
                walk(item)
        elif isinstance(value,list):
            for item in value:walk(item)
    walk(getattr(error,'details',{}))
    headers=getattr(getattr(error,'response',None),'headers',{}) or {}
    retry=max(retry,retry_delay(headers.get('retry-after',0)))
    if any('perday' in name or 'daily' in name for name in identifiers):return 'daily',False,retry
    minute=[name for name in identifiers if 'perminute' in name]
    if any('token' in name for name in minute):return 'tpm',True,retry
    if any('request' in name for name in minute):return 'rpm',True,retry
    return 'unclassified',False,retry


class RequestGuard:
    """Only approved text/endpoint; serial pacing, conservative byte-based TPM.

    UTF-8 bytes +32 are pacing units, not reported tokenizer/billing counts.
    Provider quota errors remain authoritative. Historical project consumption is
    unknown and no probe is made. Request starts persist before transport.
    """
    def __init__(self,ledger,allowed_inputs,deadline,*,clock=time.monotonic,sleep=time.sleep):
        self.ledger=Path(ledger);self.allowed=set(allowed_inputs);self.deadline=deadline
        self.clock=clock;self.sleep=sleep;self.starts=[];self.sequence=0
        if self.ledger.exists():
            for line in self.ledger.read_text().splitlines():
                event=json.loads(line)
                if event['event']=='request_start':self.starts.append(event)
            self.sequence=len(self.starts)

    def event(self,event_type,**values):
        value=dict(event=event_type,**values)
        self.ledger.parent.mkdir(parents=True,exist_ok=True)
        with self.ledger.open('a',encoding='utf-8',newline='\n') as file:
            file.write(json.dumps(value,sort_keys=True,allow_nan=False)+'\n');file.flush()
            import os
            os.fsync(file.fileno())

    def before(self,request):
        if (request.method!='POST' or request.url.host!='generativelanguage.googleapis.com'
            or request.url.port not in (None,443)
            or request.url.path not in ('/v1beta/models/gemini-embedding-2:embedContent','/v1beta/models/gemini-embedding-2:batchEmbedContents')):
            raise PolicyStop('unexpected_provider_endpoint')
        body=json.loads(request.content)
        records=body.get('requests',[body])
        if len(records)!=1 or records[0].get('outputDimensionality')!=768 or records[0].get('taskType') is not None:
            raise PolicyStop('unapproved_embedding_request_configuration')
        parts=records[0].get('content',{}).get('parts',[])
        if len(parts)!=1 or set(parts[0])!={'text'} or not isinstance(parts[0]['text'],str):
            raise PolicyStop('unapproved_embedding_content')
        text=parts[0]['text'];key=hashlib.sha256(text.encode()).hexdigest()
        if key not in self.allowed:raise PolicyStop('unapproved_embedding_input')
        if self.sequence>=185 or sum(item['input_hash']==key for item in self.starts)>=4:
            raise PolicyStop('http_attempt_limit')
        units=len(text.encode('utf-8'))+32
        while True:
            now=self.clock();window=[x for x in self.starts if x['started']>now-60]
            next_start=max(now,self.starts[-1]['started']+1 if self.starts else now)
            # At most60 local RPM; below the user-reported project100 RPM.
            if len(window)>=60:next_start=max(next_start,window[-60]['started']+60)
            if sum(x['pacing_units'] for x in window)+units>30000:
                for index,item in enumerate(window):
                    if sum(x['pacing_units'] for x in window[index+1:])+units<=30000:
                        next_start=max(next_start,item['started']+60);break
            delay=max(0,next_start-now)
            if delay>60 or next_start>=self.deadline():raise PolicyStop('quota_pacing_would_exceed_contract')
            if not delay:break
            self.event('pacing_wait',seconds=delay);self.sleep(delay)
        self.sequence+=1
        value=dict(sequence=self.sequence,input_hash=key,started=self.clock(),pacing_units=units)
        self.event('request_start',**value);self.starts.append(value)
        return self.sequence,self.clock()


class GuardedTransport(httpx.BaseTransport):
    def __init__(self,guard,underlying=None):
        self.guard=guard;self.underlying=underlying or httpx.HTTPTransport(retries=0)

    def handle_request(self,request):
        sequence,started=self.guard.before(request)
        try:
            response=self.underlying.handle_request(request)
        except Exception as error:
            self.guard.event('request_finish',sequence=sequence,duration_ms=(self.guard.clock()-started)*1000,exception_class=type(error).__name__)
            raise
        self.guard.event('request_finish',sequence=sequence,duration_ms=(self.guard.clock()-started)*1000,http_status=response.status_code)
        return response

    def close(self):self.underlying.close()


class QuotaModels:
    def __init__(self,models,guard):self.models=models;self.guard=guard

    def embed_content(self,**kwargs):
        from google.genai import errors
        try:result=self.models.embed_content(**kwargs)
        except PolicyStop as error:raise DispatchFailure(str(error),False) from None
        except errors.APIError as error:
            if error.code!=429:raise
            kind,retriable,delay=classify_quota(error)
            self.guard.event('quota_error',kind=kind,retry_after_seconds=delay if math.isfinite(delay) else None,retry_permitted=retriable and delay<=60)
            raise DispatchFailure('quota_'+kind,retriable,delay) from None
        metadata=getattr(result,'metadata',None)
        if metadata is not None:
            values=metadata.model_dump() if hasattr(metadata,'model_dump') else metadata if isinstance(metadata,dict) else {}
            counters={k:v for k,v in values.items() if type(v) is int and any(s in k for s in ('token','billable'))}
            if counters:self.guard.event('provider_usage',**counters)
        if self.guard.sequence%10==0:print('Provider responses received; HTTP attempts: '+str(self.guard.sequence),flush=True)
        return result


class ClientProxy:
    def __init__(self,client,guard):self.client=client;self.models=QuotaModels(client.models,guard)
    def close(self):self.client.close()


def quota_transport(guard):
    class AuthorizedQuotaTransport(GeminiDedicatedTransport):
        def __init__(self,*,api_key):
            from google import genai
            from google.genai import types
            options=types.HttpOptions(base_url='https://generativelanguage.googleapis.com',api_version='v1beta',timeout=30000,retry_options=types.HttpRetryOptions(attempts=1),client_args={'transport':GuardedTransport(guard),'trust_env':False})
            self.client=ClientProxy(genai.Client(vertexai=False,api_key=api_key,http_options=options),guard)
    return AuthorizedQuotaTransport
