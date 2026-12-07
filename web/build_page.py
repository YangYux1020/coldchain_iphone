"""將 web/index.html 與 web/app.js 合併打包進 r4_mobile_server/web_page.h。修改前端後執行。"""
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent
ROOT = WEB_DIR.parent

html = (WEB_DIR / 'index.html').read_text(encoding='utf-8').replace(
    '<script src="app.js"></script>',
    '<script>\n' + (WEB_DIR / 'app.js').read_text(encoding='utf-8') + '\n</script>',
)
assert ')CCWEB"' not in html
out = ROOT / 'r4_mobile_server' / 'web_page.h'
out.write_text(
    '#pragma once\n// 自動生成；R4的const字串存放程式映像，不使用大型String複製。\n'
    'const char WEB_PAGE[] = R"CCWEB(' + html + ')CCWEB";\n',
    encoding='utf-8',
)
print('Built R4 header:', out, len(html.encode('utf-8')), 'bytes')
