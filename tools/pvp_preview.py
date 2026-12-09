"""실제 계정·Discord 연결 없이 개인 체력 PVP 화면을 확인하는 로컬 미리보기."""
import json
from http.server import SimpleHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import pets
import pvp
import token_game


def main():
    with tempfile.TemporaryDirectory(prefix='polarguard-preview-') as directory:
        game=token_game.TokenGame(Path(directory)/'players.json')
        group=[pets.new_pet(2),pets.new_pet(3)]
        total,goal=0,100
        for level in range(2,31):
            total+=goal
            goal=token_game.next_xp_goal(level,goal)
        for id in ('b','r0','r1','r2'):
            game.players[f'1:{id}']=dict(token_game.new_player(),xp=total,name='북극곰' if id=='b' else f'습격자 {id[-1]}')
            if id!='b':
                game.players[f'1:{id}']['model']='fox'
        game.players['1:b'].update(pets=group,pet=[one['id'] for one in group])
        bear=pvp.unit('b','북극곰',100,30,{},stats={'speed':100},pets=group)
        crew=[pvp.unit(f'r{i}',f'습격자 {i}',100,30,{},stats={},model='fox',tier=0,style=None) for i in range(3)]
        live=dict(id='preview',target='b',captain='r0',starts_at=time.time()-180,
                  members=[dict(id=one['id'],status='joined') for one in crew])
        pvp.begin(live,bear,crew,time.time())
        next(one for one in live['units'] if one['id']=='r0')['hp']=8
        pvp.summary(live)
        game.live_raids['1']=live
        pvp.TURN_SECONDS=3600

        class Handler(SimpleHTTPRequestHandler):
            def __init__(self,*args,**kwargs):
                super().__init__(*args,directory=str(ROOT/'activity/dist'),**kwargs)

            def reply(self,data,status=200):
                body=json.dumps(data,ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header('Content-Type','application/json; charset=utf-8')
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def api(self,data=None):
                game.online['1:b']={'seen':time.time()}
                if data and data.get('action')=='live':
                    return self.reply(dict(live=[],pvp=game.live_view(1,'b'),server_time=time.time()))
                if data and data.get('action')=='live_turn':
                    game.live_act(1,'b',data,None)
                state=game.view(1,'b')
                state.update(mode='token',budget=200,balance=200,message='로컬 PVP 화면 검증 · 실제 계정과 연결되지 않음')
                self.reply(state)

            def do_GET(self):
                if urlparse(self.path).path=='/api/preview':
                    return self.api()
                super().do_GET()

            def do_POST(self):
                if urlparse(self.path).path!='/api/preview':
                    return self.reply({'error':'지원하지 않는 경로'},404)
                try:
                    self.api(json.loads(self.rfile.read(int(self.headers.get('Content-Length',0)))))
                except ValueError as exc:
                    self.reply({'error':str(exc)},400)

            def log_message(self,*args):
                pass

        server=HTTPServer(('127.0.0.1',8765),Handler)
        print('PVP 미리보기: http://127.0.0.1:8765',flush=True)
        try:
            server.serve_forever()
        finally:
            server.server_close()


if __name__=='__main__':
    main()
