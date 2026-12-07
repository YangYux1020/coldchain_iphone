"""把手機匯出的coldchain_mobile_v1 JSON匯入桌面版SQLite。
使用方式：python3 import_mobile.py
以檔案視窗選手機JSON與原本coldchain.db；不需先搬到桌面版資料夾。
每個實驗使用一筆交易匯入；重複匯入會阻擋，不覆蓋原紀錄。
"""
import json,math,sqlite3,hashlib
from pathlib import Path
import tkinter as tk
from tkinter import filedialog,messagebox


def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)


def validate(data):
 if not isinstance(data,dict) or data.get('format')!='coldchain_mobile_v1':raise ValueError('不是手機冷鏈實驗檔')
 s=data.get('session');rows=data.get('readings')
 if not isinstance(s,dict) or not isinstance(rows,list):raise ValueError('缺實驗或數據')
 if s.get('source') not in ('ARDUINO','SIMULATION'):raise ValueError('來源不合法')
 if s.get('status')=='RECORDING':raise ValueError('請先在手機結束實驗，再匯出正式紀錄')
 if s.get('status') not in ('COMPLETED','INTERRUPTED'):raise ValueError('實驗狀態不合法')
 if not isinstance(s.get('id'),str) or not s['id'] or not s.get('name'):raise ValueError('缺實驗名稱或ID')
 c=s.get('settings',{})
 for k in ('temp_limit','warning_min','shock_limit'):
  if not finite(c.get(k)):raise ValueError('缺少有效設定：'+k)
 if c['warning_min']<=0 or c['shock_limit']<=0:raise ValueError('門檻不合法')
 last_seq=-1;last_time=-1
 for r in rows:
  if not isinstance(r,dict) or r.get('source')!=s['source'] or r.get('session_id')!=s['id']:raise ValueError('資料來源／實驗編號混合')
  if not finite(r.get('seq')) or int(r['seq'])!=r['seq'] or r['seq']<=last_seq:raise ValueError('順序號重複或倒退')
  if not finite(r.get('uptime_ms')) or r['uptime_ms']<=last_time or r['uptime_ms']<0:raise ValueError('裝置時間倒退')
  last_seq=r['seq'];last_time=r['uptime_ms']
  if r.get('valid'):
   for k in ('temp_c','shock_peak_ms2','shock_count'):
    if not finite(r.get(k)):raise ValueError('感測值無效')
   if not -55<=r['temp_c']<=125 or r['shock_peak_ms2']<0 or r['shock_count']<0 or int(r['shock_count'])!=r['shock_count']:raise ValueError('感測值超出範圍')
  for k in ('forecast_minutes','ai_temp_60s'):
   if r.get(k) is not None and not finite(r[k]):raise ValueError('預測數值不合法')
 return s,rows


def import_to_database(data,db_path):
 s,rows=validate(data)
 db=sqlite3.connect(db_path,timeout=5)
 try:
  required={'experiments','readings','events','models'}
  actual={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if not required.issubset(actual):raise ValueError('請選桌面新版已建立的data/coldchain.db；不是空白檔案')
  keys={r[1] for r in db.execute('PRAGMA table_info(readings)')}
  if 'ai_temp_60s' not in keys:raise ValueError('請先用含模型功能的桌面新版開啟資料庫')
  db.execute('PRAGMA foreign_keys=ON')
  with db:
   db.execute('CREATE TABLE IF NOT EXISTS mobile_imports(session_id TEXT PRIMARY KEY,experiment_id INTEGER NOT NULL REFERENCES experiments(id))')
   if db.execute('SELECT 1 FROM mobile_imports WHERE session_id=?',(s['id'],)).fetchone():raise ValueError('這次手機實驗已匯入，不重複新增；請使用結束後的最終匯出檔')
   notes=s.get('notes','')+f"\n手機匯入；已偵測遺失{s.get('lost_samples',0)}筆；無效感測紀錄{sum(not r.get('valid') for r in rows)}筆，保留在原JSON。"
   c=dict(s['settings']);c['initial_controls']=s.get('initial_controls',{})
   cur=db.execute('''INSERT INTO experiments(name,scenario,source,started_at,ended_at,status,notes,settings_json) VALUES(?,?,?,?,?,?,?,?)''',
     (s['name'],s.get('scenario','手機實驗'),s['source'],s['started_at'],s.get('ended_at'),s['status'],notes,json.dumps(c,ensure_ascii=False)))
   eid=cur.lastrowid
   model_map={}
   for mobile_key,m in s.get('models',{}).items():
    model_json=json.dumps(m,ensure_ascii=False,sort_keys=True)
    key=hashlib.sha256(model_json.encode()).hexdigest();model_map[mobile_key]=key
    db.execute('INSERT OR IGNORE INTO models VALUES(?,?)',(key,model_json))
   for r in rows:
    if not r.get('valid'):continue
    db.execute('''INSERT INTO readings(experiment_id,received_at,source_time_s,temp_c,shock_peak_ms2,shock_count,forecast_minutes,forecast_reason,temp_status,motion_status,demo_damage_index,controls_json,ai_temp_60s,model_id,ai_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
      (eid,r['received_at'],r['uptime_ms']/1000,r['temp_c'],r['shock_peak_ms2'],r['shock_count'],r.get('forecast_minutes'),r.get('forecast_reason','手機即時外推'),r.get('temp_status',''),r.get('motion_status',''),0,json.dumps(r.get('controls',{}),ensure_ascii=False),r.get('ai_temp_60s'),model_map.get(r.get('model_id')),r.get('ai_status','未載入')))
   for event in s.get('events',[]):
    t=event.get('source_time_s');t=t if finite(t) else None
    db.execute('INSERT INTO events(experiment_id,occurred_at,source_time_s,kind,detail) VALUES(?,?,?,?,?)',(eid,event.get('occurred_at',s['started_at']),t,event.get('kind','手機事件'),event.get('detail','')))
   db.execute('INSERT INTO mobile_imports VALUES(?,?)',(s['id'],eid))
  return eid,sum(bool(r.get('valid')) for r in rows)
 finally:db.close()


if __name__=='__main__':
 root=tk.Tk();root.withdraw()
 try:
  source=filedialog.askopenfilename(title='選手機匯出的JSON',filetypes=[('手機實驗','*.json')])
  if source:
   data=json.loads(Path(source).read_text(encoding='utf-8'));validate(data)
   target=filedialog.askopenfilename(title='選桌面版 data/coldchain.db',filetypes=[('SQLite資料庫','*.db')])
   if target:
    eid,n=import_to_database(data,target)
    messagebox.showinfo('匯入完成',f'實驗 #{eid}，有效數據 {n} 筆。\n回桌面程式按查詢即可查看。')
 except (ValueError,KeyError,TypeError,sqlite3.Error,OSError) as e:messagebox.showerror('匯入失敗',str(e))
 finally:root.destroy()
