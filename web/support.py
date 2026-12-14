"""Local staff console for the studio's private support inbox."""
import argparse
import sqlite3
from pathlib import Path

SCHEMA = """
create table if not exists profiles(email text primary key,nickname text not null);
create table if not exists tickets(id integer primary key,email text not null,message text not null,reply text,created text default current_timestamp);
create index if not exists ticket_owner on tickets(email,id);
"""

def main():
    parser=argparse.ArgumentParser(description='剧本猫客服工单')
    parser.add_argument('--reply',type=int,metavar='工单编号')
    args=parser.parse_args()
    with sqlite3.connect(Path(__file__).resolve().parents[1]/'runs/studio.sqlite3') as c:
        if args.reply is None:
            for row in c.execute('select id,created,email,message from tickets where reply is null order by id'):
                print(*row,sep=' | ')
        else:
            answer=input('回复内容：').strip()
            if not 1<=len(answer)<=2000:
                parser.error('回复限 1 至 2000 字')
            if not c.execute('update tickets set reply=? where id=? and reply is null',(answer,args.reply)).rowcount:
                parser.error('工单不存在或已有回复')
            print('回复已保存')

if __name__=='__main__':
    main()
