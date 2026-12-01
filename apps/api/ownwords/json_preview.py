"""Read only complete keys and partial string values from a JSON prefix.
This is for display only; json.loads + the normal schema validate final results.
"""
import json
import re


def partial_json(raw: str):
    length=len(raw)
    def whitespace(i):
        while i<length and raw[i].isspace(): i+=1
        return i
    def string(i):
        start=i;i+=1
        while i<length:
            if raw[i]=='"': return json.loads(raw[start:i+1]),i+1,True
            if raw[i]=='\\':
                if i+1>=length: break
                if raw[i+1]=='u':
                    if i+6>length: break
                    i+=6
                else: i+=2
            else: i+=1
        value=json.loads(raw[start:i]+'"')
        # Do not send an unpaired partial Unicode surrogate over UTF-8 SSE.
        return value.encode('utf-8','replace').decode('utf-8'),length,False
    def read(i,depth=0):
        if depth>20: raise ValueError('preview nesting limit')
        i=whitespace(i)
        if i>=length: return None,i,False
        if raw[i]=='"': return string(i)
        if raw[i]=='{':
            out={};i=whitespace(i+1)
            while i<length:
                if raw[i]=='}': return out,i+1,True
                if raw[i]!='"': return out,i,False
                key,i,done=string(i)
                if not done:return out,i,False
                i=whitespace(i)
                if i>=length or raw[i]!=':':return out,i,False
                value,i,done=read(i+1,depth+1);out[key]=value
                if not done:return out,i,False
                i=whitespace(i)
                if i<length and raw[i]==',':i=whitespace(i+1);continue
                if i<length and raw[i]=='}':return out,i+1,True
                return out,i,False
            return out,i,False
        if raw[i]=='[':
            out=[];i=whitespace(i+1)
            while i<length:
                if raw[i]==']':return out,i+1,True
                value,i,done=read(i,depth+1);out.append(value)
                if not done:return out,i,False
                i=whitespace(i)
                if i<length and raw[i]==',':i=whitespace(i+1);continue
                if i<length and raw[i]==']':return out,i+1,True
                return out,i,False
            return out,i,False
        match=re.match(r'(true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)',raw[i:])
        if match:return json.loads(match[0]),i+len(match[0]),True
        return None,i,False
    value,_,_=read(0)
    return value


def anchor_preview(raw: str):
    value=partial_json(raw)
    material=value.get('material') if isinstance(value,dict) else None
    if not isinstance(material,dict):return None
    sentences=material.get('sentences',[])
    if not isinstance(sentences,list):sentences=[]
    def text(value):return value if isinstance(value,str) else ''
    return {'memory_anchor':text(material.get('memory_anchor'))[:300],
            'sentences':[{'en':text(s.get('en'))[:4000],'zh':text(s.get('zh'))[:4000]} for s in sentences[:2] if isinstance(s,dict)]}
