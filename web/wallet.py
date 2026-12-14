"""Prepaid generation credits and hosted Checkout."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

PACK = 20
SCHEMA = """
create table if not exists credit_log(id integer primary key,email text not null,amount integer not null,reason text not null);
create index if not exists credit_user on credit_log(email,id);
create table if not exists reservations(draft integer primary key,email text not null);
create table if not exists topups(id text primary key,email text not null,cents integer not null,credits integer not null,paid integer not null default 0);
"""

def price():
    value=os.getenv('SCRIPTCAT_PACK_CENTS','500')
    return int(value) if value.isascii() and value.isdigit() and 0<len(value)<=8 else 0

def enabled():
    return bool(price() and os.getenv('STRIPE_SECRET_KEY') and os.getenv('STRIPE_WEBHOOK_SECRET') and os.getenv('SCRIPTCAT_PUBLIC_URL'))

def balance(c,email):
    return c.execute('select coalesce(sum(amount),0) from credit_log where email=?',(email,)).fetchone()[0]

def reserve(c,email,ids):
    if balance(c,email)<len(ids):
        raise ValueError('冻干余额不足，请打开顶部冻干钱包充值')
    for draft in ids:
        c.execute('insert into reservations values(?,?)',(draft,email))
        c.execute("insert into credit_log(email,amount,reason) values(?,-1,'生成备选稿')",(email,))

def finish(c,draft,success):
    if not success:
        c.execute("insert into credit_log(email,amount,reason) select email,1,'生成退回' from reservations where draft=?",(draft,))
    c.execute('delete from reservations where draft=?',(draft,))

def checkout(c,email):
    if not enabled():
        raise ValueError('充值暂未开放')
    order=secrets.token_hex(16)
    cents=price()
    home=os.environ['SCRIPTCAT_PUBLIC_URL'].rstrip('/')+'/'
    fields={'mode':'payment','success_url':home+'?wallet=1&session={CHECKOUT_SESSION_ID}','cancel_url':home+'?wallet=1&cancelled=1',
            'client_reference_id':order,'line_items[0][quantity]':1,'line_items[0][price_data][currency]':'cny',
            'line_items[0][price_data][unit_amount]':cents,'line_items[0][price_data][product_data][name]':f'剧本猫 · {PACK} 冻干'}
    c.execute('insert into topups values(?,?,?,?,0)',(order,email,cents,PACK))
    c.commit()
    req=Request('https://api.stripe.com/v1/checkout/sessions',data=urlencode(fields).encode(),
                headers={'Authorization':'Bearer '+os.environ['STRIPE_SECRET_KEY']})
    try:
        with urlopen(req,timeout=15) as response:
            return json.load(response)['url']
    except Exception:
        raise ValueError('暂时无法打开收银台，请稍后重试') from None

def webhook(c,raw,header):
    secret=os.getenv('STRIPE_WEBHOOK_SECRET')
    parts=[item.split('=',1) for item in header.split(',') if '=' in item]
    stamp=next((v for k,v in parts if k=='t'),'')
    if not secret or not stamp.isdigit() or abs(time.time()-int(stamp))>300:
        raise ValueError('无效支付通知')
    signature=hmac.new(secret.encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
    if not any(k=='v1' and hmac.compare_digest(v,signature) for k,v in parts):
        raise ValueError('无效支付签名')
    event=json.loads(raw)
    if event['type'] not in ('checkout.session.completed','checkout.session.async_payment_succeeded'):
        return
    session=event['data']['object']
    settle(c,session)

def settle(c,session,email=None):
    if session.get('payment_status')!='paid' or session.get('mode')!='payment':
        return
    c.execute('begin immediate')
    row=c.execute('select email,cents,credits,paid from topups where id=?',(session.get('client_reference_id'),)).fetchone()
    if not row or (email is not None and email!=row[0]):
        return False
    if row[3]:
        return True
    if session.get('amount_total')!=row[1] or session.get('currency')!='cny':
        raise ValueError('订单金额不一致')
    c.execute('update topups set paid=1 where id=?',(session['client_reference_id'],))
    c.execute("insert into credit_log(email,amount,reason) values(?,?,'充值到账')",(row[0],row[2]))

    return True

def reconcile(c,email,session_id):
    if not isinstance(session_id,str) or not re.fullmatch(r'cs_[A-Za-z0-9_]{8,240}',session_id):
        raise ValueError('无效支付记录')
    req=Request('https://api.stripe.com/v1/checkout/sessions/'+session_id,
                headers={'Authorization':'Bearer '+os.getenv('STRIPE_SECRET_KEY','')})
    try:
        with urlopen(req,timeout=12) as response:
            session=json.load(response)
    except Exception:
        raise ValueError('暂时无法核对支付，可稍后查看钱包收支') from None
    return bool(settle(c,session,email))
