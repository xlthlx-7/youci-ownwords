"""Request/task identity, copied by AnyIO into sync endpoints and streaming workers."""
from contextvars import ContextVar
from contextlib import contextmanager
from ownwords.db import OWNER_ID
_owner=ContextVar('ownwords_owner',default=OWNER_ID)
def current_owner():return _owner.get()
@contextmanager
def owner_context(owner):
 token=_owner.set(owner)
 try:yield
 finally:_owner.reset(token)

@contextmanager
def account_operation(settings,owner):
 """Serialize this account's job submissions across processes, without blocking the event loop."""
 if not settings.auth_enabled:
  yield;return
 import os,fcntl
 from ownwords.services import problem
 root=settings.storage_root/'.account-locks';root.mkdir(mode=0o700,exist_ok=True)
 fd=os.open(root/(owner+'.lock'),os.O_CREAT|os.O_RDWR,0o600)
 with os.fdopen(fd,'a') as handle:
  try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:problem(429,'TASK_LIMIT','正在提交另一份录音，请稍后重试')
  yield
