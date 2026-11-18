"""Private desktop entry point. Session configuration arrives on inherited stdin."""
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time


def main():
    if getattr(sys,'frozen',False):
        os.environ['PATH']=str(Path(sys._MEIPASS))+os.pathsep+os.environ.get('PATH','')
    if len(sys.argv)>1 and sys.argv[1]=='--decode':
        from ._slate_decode import main as decode
        del sys.argv[1]
        decode()
        return
    # Import server libraries only after decoder dispatch, keeping OpenCV out of PyAV workers.
    import uvicorn
    from .desktop import create_app
    config=json.loads(sys.stdin.readline())
    app=create_app(config['token'],Path(config['workspace']),config.get('development',False))
    sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    sock.bind(('127.0.0.1',0))
    def parent_closed():
        sys.stdin.read()
        os._exit(0)
    threading.Thread(target=parent_closed,daemon=True).start()
    server=uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False,host='127.0.0.1'))
    def announce_ready():
        while not server.started:
            if server.should_exit: return
            time.sleep(.01)
        print(json.dumps({'port':sock.getsockname()[1]}),flush=True)
    threading.Thread(target=announce_ready,daemon=True).start()
    server.run(sockets=[sock])


if __name__=='__main__': main()
