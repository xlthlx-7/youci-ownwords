"""Atomic shared-token reservations; unknown billed outcomes retain the reservation."""
from datetime import datetime
from zoneinfo import ZoneInfo
import time
from sqlalchemy import select,update
from sqlalchemy.dialects.sqlite import insert
from ownwords.db import make_engine,sessions
from ownwords.models import Account,UsageDay,TextUsage
from ownwords.providers.transcription import ProviderError

def today():return datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
def reserve(settings,owner,tokens):
 if not settings.auth_enabled:return None
 engine=make_engine(settings)
 try:
  with sessions(engine)() as db:
   day=today()
   # First write acquires SQLite's writer lock, before checking or changing either counter.
   db.execute(insert(UsageDay).values([{'scope':scope,'day':day,'calls':0,'tokens':0} for scope in (owner,'site')]).on_conflict_do_nothing())
   user=db.scalar(select(Account).where(Account.owner_id==owner,Account.active.is_(True)))
   if not user:raise ProviderError('ACCOUNT_UNAVAILABLE','账号暂不可用，请重新登录')
   personal=db.get(UsageDay,(owner,day));site=db.get(UsageDay,('site',day))
   if not user.is_admin and personal.calls>=user.daily_limit:raise ProviderError('AI_QUOTA_EXCEEDED','今天的 AI 额度已用完，已保存的材料仍可查看，明天再继续。')
   if site.tokens+tokens>settings.ai_daily_token_budget:raise ProviderError('AI_SITE_BUDGET','公共 AI 今日额度暂时用完，请稍后或明天再试。')
   for counter in (personal,site):counter.calls+=1;counter.tokens+=tokens
   record=TextUsage(owner_id=owner,day=day,reserved=tokens,charged=tokens,status='reserved',created_at=int(time.time()))
   db.add(record);db.commit();return record.id
 finally:engine.dispose()

def settle(settings,ticket,actual=None):
 if ticket is None:return
 engine=make_engine(settings)
 try:
  with sessions(engine)() as db:
   # An atomic claim ensures settlement/recovery cannot refund a reservation twice.
   changed=db.execute(update(TextUsage).where(TextUsage.id==ticket,TextUsage.status=='reserved').values(status='settled'))
   if not changed.rowcount:db.rollback();return
   record=db.get(TextUsage,ticket)
   charged=actual if isinstance(actual,int) and not isinstance(actual,bool) and 0<=actual<=100000000 else record.reserved
   for scope in (record.owner_id,'site'):
    db.execute(update(UsageDay).where(UsageDay.scope==scope,UsageDay.day==record.day).values(tokens=UsageDay.tokens+charged-record.reserved))
   record.charged=charged;db.commit()
 finally:engine.dispose()

def estimate(body):
 # Conservative byte upper bound plus protocol overhead; output includes reasoning where applicable.
 import json
 return len(json.dumps(body['messages'],ensure_ascii=False).encode())+body.get('max_completion_tokens',body.get('max_tokens',6000))+1024

def status(db,user,settings):
 row=db.get(UsageDay,(user.owner_id,today()))
 return {'day':today(),'used':row.calls if row else 0,'limit':user.daily_limit,'remaining':None if user.is_admin else max(0,user.daily_limit-(row.calls if row else 0)),'unlimited':user.is_admin}
