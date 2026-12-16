"""Run from the repository root with python -m web.server."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
from importlib import import_module
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from statistics import median
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from web import rankings, support, wallet, board_table
from web.script_format import DIALOGUE_RULE, dialogue_marks
from skilltrain.dataset import CHAPTER

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
DB = ROOT / 'runs' / 'studio.sqlite3'
POOL = ThreadPoolExecutor(2)
PORT = 8765
draft_progress = {}
progress_lock = Lock()

def db():
    return sqlite3.connect(DB, timeout=10)



OUTLINE_LIMIT = 12000
EPISODE_LIMIT = 300

def outline_length_errors(content, parts):
    def count(text):
        return sum(not char.isspace() for char in text)

    errors = []
    total = count(content)
    if total > OUTLINE_LIMIT:
        errors.append(f'整份大纲共 {total:,} 字，超出 {total-OUTLINE_LIMIT:,} 字')
    for title, body in parts:
        size = count(body)
        if size > EPISODE_LIMIT:
            errors.append(f'{title[:40]}共 {size:,} 字，超出 {size-EPISODE_LIMIT:,} 字')
    return errors

def split_outline(content):
    """Use the same chapter boundaries as the training pipeline."""
    content = content.replace('\r\n', '\n').replace('\r', '\n').strip()
    chapters = list(CHAPTER.finditer(content))
    if chapters:
        parts = []
        seen = set()
        for index, match in enumerate(chapters):
            number = int(match.group(1))
            if number in seen:
                raise ValueError(f'大纲中 Chapter {number} 重复，请检查标题')
            seen.add(number)
            end = chapters[index + 1].start() if index + 1 < len(chapters) else len(content)
            heading, _, body = content[match.end():end].partition('\n')
            body = body.strip()
            if not body:
                raise ValueError(f'Chapter {number} 缺少大纲正文')
            title = heading.lstrip(' ：:').strip()
            label = f'第 {number} 集'
            parts.append((f'{label} · {title}' if title else label, body))
        return content[:chapters[0].start()].strip(), parts, '按项目 Chapter 标题识别'
    pattern = r'^[^\S\n]*(?:[#>*【\[（(-]+[^\S\n]*)*(?P<number>第[^\S\n]*[零〇一二两三四五六七八九十百\d]+[^\S\n]*[集回章]|(?:episode|ep)\.?[ \t]*\d+|\d+[ \t]*集)(?P<rest>[^\n]*)'
    headings = list(re.finditer(pattern, content, re.I | re.M))
    if headings:
        parts = []
        for i, match in enumerate(headings):
            rest = match['rest'].strip('】]）)* ：:—-\t')
            end = headings[i+1].start() if i+1 < len(headings) else len(content)
            body = content[match.end():end].strip()
            title = match['number']
            if rest and len(rest) <= 28 and not re.search('[。！？]', rest):
                title += ' · ' + rest
            elif rest:
                body = (rest + '\n' + body).strip()
            parts.append((title, body or title))
        return content[:headings[0].start()].strip(), parts, '按分集标题识别'
    return '', [('第 1 集', content)], '未检测到分集标题，按单集导入'


def generate(row, text, method):
    try:
        from skilltrain.agent import _complete
        paths = ([Path.home()/'.codex/skills/short-drama-write/SKILL.md'] if method == 'open'
                 else sorted((ROOT/'runs/best_result/逆袭skill 2/memory').rglob('*.md')))
        if not paths:
            raise ValueError('缺少技能材料')
        with db() as conn:
            lengths = conn.execute("select length(body) from drafts where method=? and state='完成' and length(body)>0 order by rowid desc limit 51",(method,)).fetchall()
        expected = median([r[0] for r in lengths]) if lengths else 2000
        written = 0
        def record_output(size):
            nonlocal written
            written += size
            # Output length is unknown until the provider finishes streaming.
            with progress_lock:
                draft_progress[row] = min(99, 5 + int(94 * written / expected))
        record_output(0)
        rules = '\n'.join(p.read_text() for p in paths)
        result = _complete([{'role':'system','content':rules+'\n根据用户大纲写本集可拍摄的中文剧本，仅输出正文。'+DIALOGUE_RULE},
                            {'role':'user','content':text}], model='deepseek_flash', deadline=time.monotonic()+300, on_content=record_output)
        script = dialogue_marks(result['message']['content'].strip())
        if not script:
            raise ValueError('空稿')
        state = '完成'
    except ModuleNotFoundError:
        script, state = '', '请配置 config/model_api.py 后重试'
    except Exception:
        script, state = '', '生成失败，请检查模型配置及网络后重试'
    with db() as conn:
        wallet.finish(conn,row,state=='完成')
        conn.execute('update drafts set body=?, state=? where id=?',(script,state,row))
    with progress_lock:
        draft_progress.pop(row,None)

def writing_brief(outline,intent):
    return outline + ('\n\n作者对本轮的创作意图：\n'+intent if intent else '')


def queue_editorial(conn, ep, retry=False):
    rows=conn.execute("""select e.outline,e.intent,d.body,s.result from drafts d join episodes e on e.id=d.ep
        join scores s on s.draft=d.id where e.id=? and s.state='完成' order by d.method""",(ep,)).fetchall()
    if len(rows)!=2:
        return None
    token=secrets.token_hex(12)
    changed=conn.execute("""insert into editorials values(?,'审读中',null,?)
        on conflict(ep) do update set state='审读中',result=null,token=excluded.token
        where ? and editorials.state not in ('完成','审读中')""",(ep,token,retry)).rowcount
    if changed:
        return ep,token,writing_brief(rows[0][0],rows[0][1]),[(body,json.loads(score)) for _,_,body,score in rows]


def write_editorial(ep,token,outline,drafts):
    try:
        from web.assessment import editorial_review
        result=json.dumps(editorial_review(outline,drafts),ensure_ascii=False)
        state='完成'
    except ValueError:
        state,result='责编引文或格式未通过核对',None
    except Exception:
        state,result='责编审读失败，可重试',None
    with db() as conn:
        conn.execute('update editorials set state=?,result=? where ep=? and token=?',(state,result,ep,token))


def assess_draft(draft_id, body):
    try:
        from web.assessment import score_script
        result = json.dumps(score_script(body),ensure_ascii=False)
        state = '完成'
    except ValueError:
        result, state = None, '评委输出未通过结构或引文校验'
    except ImportError as exc:
        print(f'[评分] {draft_id}: {exc}', flush=True)
        result, state = None, '评分组件加载失败，请检查服务日志后重试'
    except Exception as exc:
        print(f'[评分] {draft_id}: {type(exc).__name__}', flush=True)
        result, state = None, '模型接口调用失败' if type(exc).__name__=='AgentError' else '评分处理异常'
    with db() as conn:
        conn.execute('update scores set state=?,result=? where draft=?',(state,result,draft_id))
        episode=conn.execute('select ep from drafts where id=?',(draft_id,)).fetchone()
        task=queue_editorial(conn,episode[0]) if episode and state=='完成' else None
    if task:
        POOL.submit(write_editorial,*task)


board_jobs = set()
board_lock = Lock()


def storyboard(c, email, data):
    ep, body = data['ep'], data['body']
    if type(ep) is not int or not isinstance(body, str) or not body.strip():
        raise ValueError('请选择有正文的剧本')
    source = c.execute("""select 1 from episodes e join finals f on e.id=f.ep
                          where e.id=? and e.email=? and f.body=?""", (ep,email,body)).fetchone()
    if not source:
        raise ValueError('稿件已变更或不可用，请重新打开剧本分镜')
    key = (email, ep, hashlib.sha256(body.encode()).hexdigest())
    with board_lock:
        row = c.execute('select content from storyboards where email=? and ep=? and digest=?', key).fetchone()
        if row or data.get('generate') is not True:
            try:
                rows = board_table.parse(row[0]) if row else []
            except ValueError:
                raise ValueError('历史分镜格式无法转换，请联系管理员')
            return dict(headers=board_table.HEADERS, rows=rows, pending=email in board_jobs)
        if email in board_jobs:
            raise ValueError('已有分镜正在生成，请稍后查看')
        board_jobs.add(email)
    from skilltrain.agent import AgentError, _complete
    try:
        result = _complete(board_table.messages(body.strip()), model='deepseek_flash',
                           deadline=time.monotonic()+600)
        output = (result['message'].get('content') or '').strip()
        if not output or result['message'].get('tool_calls'):
            raise ValueError()
        rows = board_table.parse(output)
        saved = c.execute('insert into storyboards select ?,?,?,? where exists '
                          '(select 1 from episodes e join finals f on e.id=f.ep where e.id=? and e.email=? and f.body=?)',
                          (*key, json.dumps(rows,ensure_ascii=False), ep, email, body))
        if not saved.rowcount:
            raise ValueError()
        c.commit()
        return dict(headers=board_table.HEADERS, rows=rows)
    except ValueError:
        raise ValueError('分镜表格式不完整或定稿已改变，请重新打开后重试') from None
    except KeyError as exc:
        if exc.args and exc.args[0] in ('SCRIPTCAT_WRITER_BASE_URL','SCRIPTCAT_WRITER_API_KEY'):
            raise ValueError('后台未配置写作服务，请联系管理员') from None
        raise ValueError('分镜服务返回的数据格式不完整') from None
    except FileNotFoundError:
        raise ValueError('服务器缺少 storyboard-director 或配套文字分镜技能') from None
    except AgentError as exc:
        if 'config/model_api.py' in str(exc):
            raise ValueError('项目分镜 API 密钥未配置') from None
        if "finish_reason='length'" in str(exc):
            raise ValueError('分镜超出模型输出上限，请缩短单集或提高输出上限') from None
        status = re.search(r'HTTP (\d{3})', str(exc))
        if status:
            raise ValueError(f'分镜模型请求失败（HTTP {status[1]}），请联系管理员检查接口与额度') from None
        raise ValueError('分镜模型未返回完整响应，请稍后重试') from None
    except sqlite3.Error:
        raise ValueError('分镜保存失败，请检查数据库') from None
    except Exception as exc:
        print('Storyboard error', type(exc).__name__, file=sys.stderr, flush=True)
        raise ValueError('分镜未生成，请联系管理员查看服务日志') from None
    finally:
        with board_lock:
            board_jobs.discard(email)


class Handler(BaseHTTPRequestHandler):
    def reply(self, obj, status=200, cookie=None):
        data=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        if cookie:
            self.send_header('Set-Cookie',cookie)
        self.end_headers()
        self.wfile.write(data)

    def user(self,c):
        jar=SimpleCookie()
        jar.load(self.headers.get('Cookie',''))
        sid=jar.get('sid')
        return sid and c.execute('select email from sessions where token=? and expires>?',(sid.value,time.time())).fetchone()

    def do_GET(self):
        path=urlsplit(self.path).path
        if re.fullmatch(r'/covers/\d+\.(?:jpg|png)',path):
            cover=WEB/path[1:]
            if not cover.is_file():
                return self.reply({},404)
            self.send_response(200)
            self.send_header('Content-Type','image/jpeg' if cover.suffix=='.jpg' else 'image/png')
            self.send_header('Cache-Control','public, max-age=86400')
            self.end_headers()
            self.wfile.write(cover.read_bytes())
            return
        if path in ('/','/index.html','/app.js','/studio.css','/scriptcat.svg'):
            f=WEB/('index.html' if path=='/' else path[1:])
            self.send_response(200)
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Type',{'html':'text/html','js':'text/javascript','css':'text/css','svg':'image/svg+xml'}[f.suffix[1:]]+'; charset=utf-8')
            self.end_headers()
            self.wfile.write(f.read_bytes())
            return
        if path=='/api/rankings':
            return self.reply(rankings.read_cache() or {})
        if path!='/api/state':
            return self.reply({},404)
        with db() as c:
            user=self.user(c)
            rows=[]
            if user:
                for eid,title,outline,project,applied,group_id,intent in c.execute('select id,title,outline,project,applied,group_id,intent from episodes where email=? order by id',user):
                    drafts=[dict(id=i,method=m,state=s,body=b) for i,m,s,b in c.execute('select id,method,state,body from drafts where ep=? order by method',(eid,))]
                    for draft in drafts:
                        with progress_lock:
                            draft['progress'] = 100 if draft['state']=='完成' else draft_progress.get(draft['id'],0)
                        score=c.execute('select state,result from scores where draft=?',(draft['id'],)).fetchone()
                        draft['scoreState']=score[0] if score else None
                        draft['score']=json.loads(score[1]) if score and score[1] else None
                    work=c.execute('select body,version from working where ep=?',(eid,)).fetchone()
                    history=c.execute('select id,body from snapshots where ep=? order by id desc',(eid,)).fetchall()
                    final=c.execute('select version,body from finals where ep=?',(eid,)).fetchone()
                    editorial=c.execute('select state,result from editorials where ep=?',(eid,)).fetchone()
                    rounds=[json.loads(r[0]) for r in c.execute('select snapshot from draft_rounds where ep=? order by id desc',(eid,))]
                    rows.append(dict(intent=intent,rounds=rounds,editorState=editorial[0] if editorial else None,
                                     review=json.loads(editorial[1]) if editorial and editorial[1] else None,final=dict(version=final[0],body=final[1]) if final else None,
                                     work=dict(body=work[0],version=work[1]) if work else None,
                                     history=[dict(id=i,body=b) for i,b in history],id=eid,title=title,outline=outline,project=project,group=group_id,applied=applied,drafts=drafts))
            funds=None
            nickname=''
            if user:
                profile=c.execute('select nickname from profiles where email=?',user).fetchone()
                nickname=profile[0] if profile else ''
                funds=dict(balance=wallet.balance(c,user[0]),enabled=wallet.enabled(),price=wallet.price(),pack=wallet.PACK,
                           history=c.execute('select reason,amount from credit_log where email=? order by id desc limit 20',user).fetchall())
            self.reply(dict(user=user and user[0],episodes=rows,wallet=funds,nickname=nickname))

    def do_POST(self):
        origin=self.headers.get('Origin','')
        if self.path=='/api/stripe-webhook':
            try:
                length=int(self.headers.get('Content-Length',0))
                if not 0<length<=300000: raise ValueError('无效通知')
                with db() as c: wallet.webhook(c,self.rfile.read(length),self.headers.get('Stripe-Signature',''))
                return self.reply({})
            except (ValueError,KeyError,TypeError):
                return self.reply({'error':'无效支付通知'},400)
        if origin not in (os.getenv('SCRIPTCAT_PUBLIC_URL','/').rstrip('/') or 'unconfigured',f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}'):
            return self.reply({'error':'请求来源无效'},403)
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<=300000:
                raise ValueError('文件过大或为空')
            raw=self.rfile.read(size)
            with db() as c:
                if self.path in ('/api/login','/api/register'):
                    a=json.loads(raw)
                    email=a['email'].strip().lower()
                    password=a['password']
                    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email) or not 8<=len(password)<=256:
                        raise ValueError('请输入邮箱和 8 至 256 位密码')
                    row=c.execute('select salt,hash from users where email=?',(email,)).fetchone()
                    salt=row[0] if row else secrets.token_bytes(16)
                    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000)
                    if self.path.endswith('register'):
                        if row:
                            raise ValueError('邮箱已注册')
                        c.execute("insert into credit_log(email,amount,reason) values(?,6,'体验冻干')",(email,))
                        c.execute('insert into users values(?,?,?)',(email,salt,digest))
                    elif not row or not hmac.compare_digest(row[1],digest):
                        raise ValueError('邮箱或密码错误')
                    token=secrets.token_urlsafe(32)
                    c.execute('insert into sessions values(?,?,?)',(token,email,time.time()+604800))
                    c.commit()
                    return self.reply({},cookie=f'sid={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800')
                user=self.user(c)
                if not user:
                    return self.reply({'error':'请重新登录'},401)
                if self.path in ('/api/storyboard','/api/storyboard.xlsx'):
                    data=json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError('请求格式错误')
                    if self.path.endswith('.xlsx'):
                        data['generate'] = False
                        rows = storyboard(c,user[0],data)['rows']
                        if not rows:
                            raise ValueError('请先生成分镜')
                        contents = board_table.excel(rows)
                        self.send_response(200)
                        self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                        self.send_header('Content-Disposition','attachment; filename="storyboard.xlsx"')
                        self.send_header('Cache-Control','no-store')
                        self.send_header('Content-Length',str(len(contents)))
                        self.end_headers()
                        return self.wfile.write(contents)
                    return self.reply(storyboard(c,user[0],data))
                if self.path=='/api/profile':
                    nickname=json.loads(raw)['nickname'].strip()
                    if not 1<=len(nickname)<=32:
                        raise ValueError('昵称限 1 至 32 字')
                    c.execute('insert into profiles values(?,?) on conflict(email) do update set nickname=excluded.nickname',(user[0],nickname))
                    c.commit()
                    return self.reply({})
                if self.path=='/api/password':
                    data=json.loads(raw)
                    current,new=data['current'],data['password']
                    if not 8<=len(new)<=256 or len(current)>256 or current==new:
                        raise ValueError('新密码需为 8 至 256 位，且与旧密码不同')
                    c.execute('begin immediate')
                    salt,digest=c.execute('select salt,hash from users where email=?',user).fetchone()
                    if not hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',current.encode(),salt,600000),digest):
                        raise ValueError('当前密码错误')
                    salt=secrets.token_bytes(16)
                    c.execute('update users set salt=?,hash=? where email=?',(salt,hashlib.pbkdf2_hmac('sha256',new.encode(),salt,600000),user[0]))
                    c.execute('delete from sessions where email=?',user)
                    c.commit()
                    return self.reply({},cookie='sid=; Path=/; HttpOnly; Max-Age=0; SameSite=Strict')
                if self.path in ('/api/support','/api/support-list'):
                    if self.path=='/api/support':
                        message=json.loads(raw)['message'].strip()
                        if not 1<=len(message)<=2000:
                            raise ValueError('问题描述限 1 至 2000 字')
                        c.execute('insert into tickets(email,message) values(?,?)',(user[0],message))
                        c.commit()
                    tickets=c.execute('select id,message,reply from tickets where email=? order by id desc',user).fetchall()
                    return self.reply({'tickets':tickets})
                if self.path=='/api/payment-status':
                    session_id=json.loads(raw)['session']
                    return self.reply({'paid':wallet.reconcile(c,user[0],session_id)})
                if self.path=='/api/checkout':
                    return self.reply({'url':wallet.checkout(c,user[0])})
                if self.path=='/api/logout':
                    jar=SimpleCookie(self.headers['Cookie'])
                    c.execute('delete from sessions where token=?',(jar['sid'].value,))
                    return self.reply({},cookie='sid=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict')
                editorial_task=None
                assessments=[]
                jobs=[]
                if self.path in ('/api/preview','/api/upload'):
                    from urllib.parse import unquote
                    project=unquote(self.headers.get('X-Title','大纲'))[:100]
                    content=raw.decode('utf-8-sig').strip()
                    if not content or '\x00' in content:
                        raise ValueError('请选择 UTF-8 文本大纲')
                    preface,parts,mode=split_outline(content)
                    if len(parts)>60:
                        raise ValueError('每次最多导入 60 集')
                    errors=outline_length_errors(content,parts)
                    if errors:
                        return self.reply({'error':'请缩短以下内容后重新上传：\n'+'\n'.join(errors)},400)
                    if self.path=='/api/preview':
                        return self.reply({'titles':[title for title,_ in parts], 'mode':mode})
                    project=project.strip()
                    if not project:
                        raise ValueError('请输入剧本名称')
                    group_id=secrets.token_hex(12)
                    first=None
                    for title,body in parts:
                        outline='\n\n'.join(filter(None,(preface,body or title)))
                        ep=c.execute('insert into episodes(email,project,title,outline,group_id) values(?,?,?,?,?)',(user[0],project,title,outline,group_id)).lastrowid
                        first=first or ep
                        for method in ('open','trained'):
                            i=secrets.randbelow(2**52)+1
                            c.execute("insert into drafts(id,ep,method,state,body) values(?,?,?,'待生成','')",(i,ep,method))
                elif self.path=='/api/generate':
                    data=json.loads(raw)
                    ids=data['episodes']
                    if not isinstance(ids,list) or not 1<=len(ids)<=60 or any(type(i)!=int for i in ids):
                        raise ValueError('请选择要生成的分集')
                    slots=','.join('?' for _ in ids)
                    c.execute('begin immediate')
                    intents=data.get('intents',{})
                    if not isinstance(intents,dict) or any(not isinstance(v,str) or len(v)>1000 for v in intents.values()):
                        raise ValueError('创作意图限 1000 字')
                    if 'replaceDraft' in data:
                        if len(ids)!=1:
                            raise ValueError('重新生成时请选择一集')
                        ep=ids[0]
                        previous=c.execute('select intent from episodes where id=? and email=? and group_id=?',(ep,user[0],data['group'])).fetchone()
                        pair=c.execute('select id,body,state from drafts where ep=? order by method',(ep,)).fetchall()
                        if not previous or len(pair)!=2 or pair[0][0]!=data['replaceDraft'] or any(r[2]!='完成' for r in pair):
                            raise ValueError('候选稿已变化，请刷新')
                        review=c.execute('select state,result from editorials where ep=?',(ep,)).fetchone()
                        if (review and review[0]=='审读中') or c.execute("select 1 from scores where draft in (?,?) and state='评分中'",(pair[0][0],pair[1][0])).fetchone():
                            raise ValueError('请等待本轮评估完成')
                        snapshot=dict(intent=previous[0],bodies=[r[1] for r in pair],review=json.loads(review[1]) if review and review[1] else None)
                        c.execute('insert into draft_rounds(ep,snapshot) values(?,?)',(ep,json.dumps(snapshot,ensure_ascii=False)))
                        c.execute('delete from editorials where ep=?',(ep,))
                        c.execute('delete from scores where draft in (?,?)',(pair[0][0],pair[1][0]))
                        c.execute('update episodes set applied=null where id=?',(ep,))
                        for old_id,_,_ in pair:
                            c.execute("update drafts set id=?,body='',state='待生成' where id=?",(secrets.randbelow(2**52)+1,old_id))
                    pending=c.execute(f"""select d.id,e.title||char(10)||e.outline,d.method,e.id
                        from drafts d join episodes e on e.id=d.ep
                        where e.email=? and e.group_id=? and e.id in ({slots}) and d.state='待生成' """,
                        (user[0],data['group'],*ids)).fetchall()
                    wallet.reserve(c,user[0],[row[0] for row in pending])
                    for draft_id,outline,method,ep in pending:
                        intent=intents.get(str(ep),'').strip()
                        c.execute('update episodes set intent=? where id=?',(intent,ep))
                        jobs.append((draft_id,writing_brief(outline,intent),method))
                    c.executemany("update drafts set state='生成中' where id=?",[(job[0],) for job in jobs])
                    first=None
                elif self.path=='/api/assess':
                    ep=json.loads(raw)['ep']
                    c.execute('begin immediate')
                    pair=c.execute("select d.id,d.body from drafts d join episodes e on e.id=d.ep where e.email=? and e.id=? and d.state='完成' and length(trim(d.body))>0",(user[0],ep)).fetchall()
                    if len(pair)!=2:
                        raise ValueError('请先生成两份备选稿')
                    for draft_id,body in pair:
                        changed=c.execute("""insert into scores values(?,'评分中',null)
                            on conflict(draft) do update set state='评分中',result=null
                            where scores.state not in ('完成','评分中')""",(draft_id,)).rowcount
                        if changed:
                            assessments.append((draft_id,body))
                    if not assessments:
                        editorial_task=queue_editorial(c,ep,retry=True)
                    first=None
                elif self.path=='/api/delivery':
                    from web.delivery import build_docx
                    data=json.loads(raw)
                    choices=data['episodes']
                    if not isinstance(choices,dict) or not choices or len(choices)>60:
                        raise ValueError('请选择分集')
                    package=[]
                    project=None
                    for eid,title,project,work,wv,final,fv in c.execute("""select e.id,e.title,e.project,w.body,w.version,f.body,f.version
                        from episodes e join working w on w.ep=e.id left join finals f on f.ep=e.id
                        where e.email=? and e.group_id=? order by e.id""",(user[0],data['group'])):
                        choice=choices.get(str(eid))
                        if choice is None:
                            continue
                        if choice==['final',fv] and final is not None:
                            package.append((title,'定稿',final))
                        elif choice==['work',wv]:
                            package.append((title,'工作稿',work))
                        else:
                            raise ValueError('所选版本已更新，请重新打开交稿包')
                    if len(package)!=len(choices):
                        raise ValueError('部分分集不可用，请重新选择')
                    contents=build_docx(project,package)
                    self.send_response(200)
                    self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(len(contents)))
                    self.end_headers()
                    self.wfile.write(contents)
                    return
                elif self.path=='/api/delete-project':
                    group=json.loads(raw)['group']
                    if not isinstance(group,str) or not group:
                        raise ValueError('请选择剧本')
                    scope='select id from episodes where email=? and group_id=?'
                    args=(user[0],group)
                    c.execute(f'delete from scores where draft in (select id from drafts where ep in ({scope}))',args)
                    for draft, in c.execute(f'select draft from reservations join drafts on drafts.id=reservations.draft where drafts.ep in ({scope})',args).fetchall():
                        wallet.finish(c,draft,False)
                    for table in ('working','snapshots','finals','editorials','draft_rounds','storyboards'):
                        c.execute(f'delete from {table} where ep in ({scope})',args)
                    c.execute(f'delete from drafts where ep in ({scope})',args)
                    c.execute('delete from episodes where email=? and group_id=?',args)
                    first=None
                elif self.path=='/api/apply':
                    data=json.loads(raw)
                    c.execute('begin immediate')
                    draft=c.execute("select e.id,d.body from episodes e join drafts d on d.ep=e.id where e.email=? and d.id=? and d.state='完成' and length(trim(d.body))>0",(user[0],data['id'])).fetchone()
                    if not draft:
                        raise ValueError('该备选稿尚不可应用')
                    ep,body=draft
                    work=c.execute('select body,version from working where ep=?',(ep,)).fetchone()
                    if data.get('version',0)!=(work[1] if work else 0):
                        raise ValueError('工作稿版本已更新，请刷新后再应用')
                    if work:
                        c.execute('insert into snapshots(ep,body) values(?,?)',(ep,work[0]))
                    c.execute('insert into working values(?,?,1) on conflict(ep) do update set body=excluded.body,version=version+1',(ep,body))
                    c.execute('update episodes set applied=? where id=?',(data['id'],ep))
                    first=None
                elif self.path=='/api/finalize':
                    data=json.loads(raw)
                    c.execute('begin immediate')
                    work=c.execute('select w.version,w.body from working w join episodes e on e.id=w.ep where e.email=? and w.ep=?',(user[0],data['ep'])).fetchone()
                    if not work or work[0]!=data['version'] or not work[1].strip():
                        raise ValueError('请刷新并核对当前工作稿后再定稿')
                    c.execute('insert or replace into finals(ep,version,body) values(?,?,?)',(data['ep'],work[0],work[1]))
                    first=None
                elif self.path=='/api/rewrite':
                    data=json.loads(raw)
                    work=c.execute('select w.body,w.version from working w join episodes e on e.id=w.ep where e.email=? and w.ep=?',(user[0],data['ep'])).fetchone()
                    if not work or work[1]!=data['version']:
                        return self.reply({'error':'工作稿已更新，请刷新后重新选段'},409)
                    body=work[0]
                    start,end=data['start'],data['end']
                    intent=data['intent'].strip()
                    if not (type(start) is int and type(end) is int and 0<=start<end<=len(body) and body[start:end].strip() and 0<len(intent)<=1200):
                        raise ValueError('请选择正文并填写修改要求')
                    material={'前文':body[max(0,start-1500):start],'选中原文':body[start:end],'后文':body[end:end+1500],'修改要求':intent}
                    try:
                        from skilltrain.agent import _complete
                        result=_complete([{'role':'system','content':'你是中文剧本责编。按作者要求仅改写选中原文。衔接上下文，保留剧本格式和换行。只输出替换文本，不重复上下文，不添加说明。完整对白行遵循以下规则，选区只包含半句时保留原边界。'+DIALOGUE_RULE},
                                          {'role':'user','content':json.dumps(material,ensure_ascii=False)}],
                                         model='deepseek_flash',deadline=time.monotonic()+180)
                        replacement=result['message']['content']
                        if not replacement.strip():
                            raise ValueError('空稿')
                    except Exception:
                        return self.reply({'error':'改写生成失败，请稍后重试'},502)
                    return self.reply({'replacement':replacement})
                elif self.path=='/api/save':
                    data=json.loads(raw)
                    if not isinstance(data['body'],str):
                        raise ValueError('无效正文')
                    changed=c.execute('update working set body=?,version=version+1 where ep=? and version=? and ep in (select id from episodes where email=?)',(data['body'],data['ep'],data['version'],user[0])).rowcount
                    if not changed:
                        return self.reply({'error':'工作稿已更新，请先导出当前修改，再刷新核对'},409)
                    c.commit()
                    return self.reply({'version':data['version']+1})
                elif self.path=='/api/retry':
                    c.execute('begin immediate')
                    i=json.loads(raw)['id']
                    job=c.execute("select d.id,e.title||char(10)||e.outline,d.method,e.intent from drafts d join episodes e on d.ep=e.id where d.id=? and e.email=? and d.state not in ('生成中','完成','待生成')",(i,user[0])).fetchone()
                    if job and c.execute("update drafts set state='生成中' where id=? and state not in ('生成中','完成','待生成')",(i,)).rowcount:
                        wallet.reserve(c,user[0],[i])
                        jobs.append((job[0],writing_brief(job[1],job[3]),job[2]))
                    first=None
                else:
                    return self.reply({},404)
                c.commit()
                if editorial_task:
                    POOL.submit(write_editorial,*editorial_task)
                for task in assessments:
                    POOL.submit(assess_draft,*task)
                for job in jobs:
                    POOL.submit(generate,*job)
                self.reply({'first':first})
        except (ValueError,KeyError,TypeError) as e:
            self.reply({'error':str(e)[:120]},400)

if __name__=='__main__':
    # The desktop launcher may invoke the system interpreter even when the
    # project's virtual environment contains the scoring dependencies.
    try:
        import_module('xlsxwriter')
        import_module('docs.六指标校准.formal')
    except ImportError as exc:
        venv = ROOT / '.venv'
        executable = venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        if Path(sys.prefix).resolve() != venv.resolve() and executable.is_file():
            os.execv(str(executable), [str(executable), '-m', 'web.server'])
        raise SystemExit(f'评分组件加载失败：{exc}。请安装 web/requirements.txt 中的依赖，并检查 config/model_api.py。') from exc
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    DB.parent.mkdir(exist_ok=True)
    with db() as c:
        c.executescript("""
        create table if not exists users(email text primary key,salt blob,hash blob);
        create table if not exists sessions(token text primary key,email text,expires real);
        create table if not exists episodes(id integer primary key,email text,project text,title text,outline text);
        create table if not exists storyboards(email text,ep integer,digest text,content text,primary key(email,ep,digest));
        create table if not exists finals(ep integer primary key,version integer,body text);
        create table if not exists scores(draft integer primary key,state text,result text);
        update scores set state='评分中断，可重试' where state='评分中';
        create table if not exists editorials(ep integer primary key,state text,result text,token text);
        update editorials set state='审读中断，可重试' where state='审读中';
        create table if not exists draft_rounds(id integer primary key,ep integer,snapshot text);
        create table if not exists working(ep integer primary key,body text not null,version integer not null);
        create table if not exists snapshots(id integer primary key,ep integer not null,body text not null);
        create table if not exists drafts(id integer primary key,ep integer,method text,state text,body text);
        update drafts set state='服务已重启，请重试' where state='生成中';
        """)
        c.executescript(wallet.SCHEMA)
        c.executescript(support.SCHEMA)
        c.execute("insert into credit_log(email,amount,reason) select email,6,'体验冻干' from users where not exists(select 1 from credit_log where credit_log.email=users.email)")
        for draft, in c.execute('select draft from reservations').fetchall():
            wallet.finish(c,draft,False)
        columns={r[1] for r in c.execute('pragma table_info(episodes)')}
        for name,kind in [('applied','integer'),('group_id','text'),('intent',"text not null default ''")]:
            if name not in columns:
                c.execute(f'alter table episodes add column {name} {kind}')
        c.execute("insert or ignore into working select e.id,d.body,1 from episodes e join drafts d on d.id=e.applied where d.state='完成'")
        # Old imports had no group id. Each upload inserted its episodes consecutively.
        previous=None
        for eid,email,title,gid in c.execute('select id,email,project,group_id from episodes order by id').fetchall():
            if gid is None:
                if previous!=(email,title):
                    legacy_group=secrets.token_hex(12)
                c.execute('update episodes set group_id=? where id=?',(legacy_group,eid))
                previous=(email,title)
            else:
                previous=None
    rankings.start()
    server.serve_forever()
