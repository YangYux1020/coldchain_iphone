"""HTML/JS合併成單一離線網頁，並嵌入R4的C++常數。修改前端後執行。"""
from pathlib import Path
p=Path(__file__).resolve().parent
html=(p/'index.html').read_text(encoding='utf-8').replace('<script src="app.js"></script>','<script>\n'+(p/'app.js').read_text(encoding='utf-8')+'\n</script>')
(p/'iphone_test.html').write_text(html,encoding='utf-8')
assert ')CCWEB"' not in html
(p/'r4_mobile_server'/'web_page.h').write_text('#pragma once\n// 自動生成；R4的const字串存放程式映像，不使用大型String複製。\nconst char WEB_PAGE[] = R"CCWEB('+html+')CCWEB";\n',encoding='utf-8')
print('Built offline page and R4 header:',len(html.encode('utf-8')),'bytes')
