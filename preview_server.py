"""先用電腦提供iPhone測試頁：同一WiFi下Safari輸入列出的網址。
這個伺服器只提供前端模擬，不會冒充Arduino數據。
"""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import functools,socket

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    handler=functools.partial(SimpleHTTPRequestHandler,directory=str(root))
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try:s.connect(('192.0.2.1',80));ip=s.getsockname()[0]
    except OSError:ip='電腦區域網路IP'
    finally:s.close()
    print(f'電腦測試：http://localhost:8000/iphone_test.html')
    print(f'iPhone同Wi-Fi測試：http://{ip}:8000/iphone_test.html')
    print('僅供區域網路測試；Ctrl+C停止。實際運送請燒錄R4網頁伺服器。')
    ThreadingHTTPServer(('0.0.0.0',8000),handler).serve_forever()
