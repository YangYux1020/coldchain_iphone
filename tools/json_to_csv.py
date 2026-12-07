"""純 JSON 實驗資料整理工具（免 SQLite）。

使用方式：
1. 把手機匯出的 *.json 全部放進同目錄下的 experiments/ 資料夾。
2. 執行：python json_to_csv.py
3. 會自動印出各趟摘要，並在 experiments/ 產生 Excel 可直接開啟的：
   - all_summary.csv  （每趟實驗總覽：時間、高低溫、升溫幅度、震動總次數、備註與事件）
   - all_readings.csv （全部實驗每筆 15 秒感測紀錄，方便直接畫曲線圖）
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXP_DIR = ROOT / 'experiments'


def load_experiments(folder: Path):
    items = []
    for path in sorted(folder.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as e:
            print(f'[略過] {path.name}: JSON 讀取失敗 ({e})')
            continue
        if not isinstance(data, dict) or data.get('format') != 'coldchain_mobile_v1':
            continue
        items.append((path, data))
    return items


def main():
    EXP_DIR.mkdir(exist_ok=True)
    items = load_experiments(EXP_DIR)
    if not items:
        print(f'目前 {EXP_DIR} 裡還沒有手機匯出的 JSON 檔。')
        print('請把 iPhone 匯出的 *.json 放進這個資料夾後，再執行一次 python json_to_csv.py。')
        return

    summary_rows = []
    reading_rows = []

    for path, data in items:
        s = data.get('session', {})
        readings = data.get('readings', [])
        valid_rows = [r for r in readings if r.get('valid')]
        temps = [r['temp_c'] for r in valid_rows if isinstance(r.get('temp_c'), (int, float))]
        shocks = [r['shock_peak_ms2'] for r in valid_rows if isinstance(r.get('shock_peak_ms2'), (int, float))]
        total_events = sum(int(r.get('shock_count', 0)) for r in valid_rows)

        duration_min = 0.0
        if len(valid_rows) >= 2:
            duration_min = (valid_rows[-1]['uptime_ms'] - valid_rows[0]['uptime_ms']) / 60000.0

        manual_events = ' | '.join(
            f"{ev.get('kind', '')}:{ev.get('detail', '')}".strip(':')
            for ev in s.get('events', [])
            if ev.get('kind') not in ('頁面進入背景', '頁面回到前景')
        )

        melt_val = s.get('melted')
        melt_str = '已融化(1)' if melt_val == 1 else ('未融化(0)' if melt_val == 0 else '未標記')

        summary_rows.append({
            'file': path.name,
            'name': s.get('name', ''),
            'scenario': s.get('scenario', ''),
            'source': s.get('source', ''),
            'status': s.get('status', ''),
            'melted': melt_str,
            'started_at': s.get('started_at', ''),
            'ended_at': s.get('ended_at', ''),
            'duration_min': round(duration_min, 2),
            'valid_count': len(valid_rows),
            'lost_samples': s.get('lost_samples', 0),
            'start_temp_c': round(temps[0], 2) if temps else '',
            'end_temp_c': round(temps[-1], 2) if temps else '',
            'min_temp_c': round(min(temps), 2) if temps else '',
            'max_temp_c': round(max(temps), 2) if temps else '',
            'avg_temp_c': round(sum(temps) / len(temps), 2) if temps else '',
            'max_shock_ms2': round(max(shocks), 2) if shocks else '',
            'avg_shock_ms2': round(sum(shocks) / len(shocks), 2) if shocks else '',
            'total_shock_events': total_events,
            'notes': s.get('notes', '').replace('\n', ' '),
            'events': manual_events,
        })

        t0 = valid_rows[0]['uptime_ms'] if valid_rows else 0
        for r in readings:
            elapsed_s = (r['uptime_ms'] - t0) / 1000.0 if isinstance(r.get('uptime_ms'), (int, float)) else ''
            reading_rows.append({
                'experiment_name': s.get('name', ''),
                'file': path.name,
                'source': s.get('source', ''),
                'seq': r.get('seq', ''),
                'elapsed_s': round(elapsed_s, 1) if isinstance(elapsed_s, float) else '',
                'received_at': r.get('received_at', ''),
                'valid': r.get('valid', False),
                'temp_c': r.get('temp_c', ''),
                'shock_peak_ms2': r.get('shock_peak_ms2', ''),
                'shock_count': r.get('shock_count', ''),
                'temp_status': r.get('temp_status', ''),
                'motion_status': r.get('motion_status', ''),
            })

    summary_path = EXP_DIR / 'all_summary.csv'
    with summary_path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        writer.writerows(summary_rows)

    readings_path = EXP_DIR / 'all_readings.csv'
    if reading_rows:
        with readings_path.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(reading_rows[0].keys()))
            writer.writeheader()
            writer.writerows(reading_rows)

    print(f'已整理 {len(summary_rows)} 趟實驗（共 {len(reading_rows)} 筆數據）：')
    for row in summary_rows:
        print(
            f"  - {row['name']} ({row['status']}) | {row['valid_count']} 筆 / {row['duration_min']} 分 | "
            f"溫度 {row['start_temp_c']} -> {row['end_temp_c']}°C (最高 {row['max_temp_c']}°C) | "
            f"震動 {row['total_shock_events']} 次 (峰值 {row['max_shock_ms2']} m/s²)"
        )
    print(f'總覽表：{summary_path}')
    print(f'明細表：{readings_path}')


if __name__ == '__main__':
    main()
