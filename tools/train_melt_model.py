"""雪糕「融化／不融化」二分類模型訓練腳本（溫度＋震動，純 JSON 免 SQLite、免第三方套件）。

使用方式：
1. 把每趟已完成且標記好「未融化(0) / 已融化(1)」的手機匯出 *.json 放進 experiments/。
2. 執行：python train_melt_model.py
3. 會自動進行留一交叉驗證 (LOOCV)、印出準確率與溫度／震動特徵權重，
   並在 experiments/melt_model.json 輸出可直接載入 iPhone 網頁的模型檔。
"""
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / 'experiments'
FEATURES = [
    'max_temp_c',
    'avg_temp_c',
    'duration_min',
    'max_shock_ms2',
    'avg_shock_ms2',
]
FEATURE_ZH = {
    'max_temp_c': '最高溫度 (°C)',
    'avg_temp_c': '平均溫度 (°C)',
    'duration_min': '運送時長 (分鐘)',
    'max_shock_ms2': '最大震動峰值 (m/s²)',
    'avg_shock_ms2': '平均震動強度 (m/s²)',
}


def sigmoid(z: float) -> float:
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def extract_label(session: dict):
    val = session.get('melted')
    if val in (0, 1) and not isinstance(val, bool):
        return int(val)
    text = str(session.get('notes', ''))
    if '融化=1' in text or 'melted=1' in text:
        return 1
    if '融化=0' in text or 'melted=0' in text:
        return 0
    return None


def extract_features(readings: list):
    valid = [
        r for r in readings
        if r.get('valid')
        and isinstance(r.get('temp_c'), (int, float))
        and isinstance(r.get('shock_peak_ms2'), (int, float))
        and isinstance(r.get('uptime_ms'), (int, float))
    ]
    if not valid:
        return None
    temps = [float(r['temp_c']) for r in valid]
    shocks = [float(r['shock_peak_ms2']) for r in valid]
    duration_min = max(0.0, (valid[-1]['uptime_ms'] - valid[0]['uptime_ms']) / 60000.0)
    return [
        max(temps),
        sum(temps) / len(temps),
        duration_min,
        max(shocks),
        sum(shocks) / len(shocks),
    ]


def standardize_fit(X: list):
    n = len(X)
    d = len(X[0])
    means = [sum(row[j] for row in X) / n for j in range(d)]
    scales = []
    for j in range(d):
        var = sum((row[j] - means[j]) ** 2 for row in X) / n
        sd = math.sqrt(var)
        scales.append(sd if sd > 1e-6 else 1.0)
    Xs = [[(row[j] - means[j]) / scales[j] for j in range(d)] for row in X]
    return Xs, means, scales


def fit_logistic(Xs: list, y: list, l2: float = 0.5, lr: float = 0.2, epochs: int = 2000):
    n = len(Xs)
    d = len(Xs[0])
    w = [0.0] * d
    b = 0.0
    for _ in range(epochs):
        gw = [0.0] * d
        gb = 0.0
        for i in range(n):
            z = b + sum(w[j] * Xs[i][j] for j in range(d))
            err = sigmoid(z) - y[i]
            gb += err
            for j in range(d):
                gw[j] += err * Xs[i][j]
        b -= lr * (gb / n)
        for j in range(d):
            w[j] -= lr * ((gw[j] + l2 * w[j]) / n)
    return w, b


def predict_prob(x: list, means: list, scales: list, w: list, b: float) -> float:
    z = b + sum(w[j] * (x[j] - means[j]) / scales[j] for j in range(len(w)))
    return sigmoid(z)


def load_dataset(folder: Path):
    rows = []
    skipped_unlabeled = []
    for path in sorted(folder.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or data.get('format') != 'coldchain_mobile_v1':
            continue
        s = data.get('session', {})
        label = extract_label(s)
        if label is None:
            skipped_unlabeled.append(path.name)
            continue
        feats = extract_features(data.get('readings', []))
        if feats is None:
            continue
        rows.append({
            'file': path.name,
            'name': s.get('name', path.stem),
            'source': s.get('source', 'ARDUINO'),
            'x': feats,
            'y': label,
        })
    return rows, skipped_unlabeled


def main():
    parser = argparse.ArgumentParser(description='訓練溫度＋震動融化二分類模型')
    parser.add_argument('--dir', type=Path, default=DEFAULT_DIR, help='實驗 JSON 資料夾')
    parser.add_argument('--out', type=Path, default=None, help='輸出模型 JSON 路徑')
    parser.add_argument('--l2', type=float, default=0.5, help='L2 正則化強度')
    args = parser.parse_args()

    exp_dir: Path = args.dir
    exp_dir.mkdir(exist_ok=True)
    rows, skipped = load_dataset(exp_dir)

    if skipped:
        print(f'[略過未標記融化結果的檔案 {len(skipped)} 筆]：' + ', '.join(skipped))

    if len(rows) < 4:
        print(f'目前只有 {len(rows)} 筆已標記的實驗檔，至少需要 4 筆（且同時包含未融化=0 與 已融化=1）。')
        print('請在手機「實驗紀錄」選取開箱結果（或按清單的「標記融化」）後重新匯出到 experiments/。')
        return

    ys = [r['y'] for r in rows]
    n0 = ys.count(0)
    n1 = ys.count(1)
    if n0 == 0 or n1 == 0:
        print(f'標籤不平衡：未融化(0)={n0} 筆、已融化(1)={n1} 筆。兩種類別都至少需要 1 筆才能訓練二分類模型！')
        return

    X = [r['x'] for r in rows]

    # 1. Leave-One-Out 交叉驗證（適合小樣本）
    correct = 0
    tp = tn = fp = fn = 0
    for i in range(len(rows)):
        X_tr = [X[k] for k in range(len(rows)) if k != i]
        y_tr = [ys[k] for k in range(len(rows)) if k != i]
        if len(set(y_tr)) < 2:
            pred = y_tr[0]
        else:
            Xs_tr, m_tr, s_tr = standardize_fit(X_tr)
            w_tr, b_tr = fit_logistic(Xs_tr, y_tr, l2=args.l2)
            pred = 1 if predict_prob(X[i], m_tr, s_tr, w_tr, b_tr) >= 0.5 else 0
        if pred == ys[i]:
            correct += 1
        if ys[i] == 1 and pred == 1:
            tp += 1
        elif ys[i] == 0 and pred == 0:
            tn += 1
        elif ys[i] == 0 and pred == 1:
            fp += 1
        else:
            fn += 1
    loo_acc = correct / len(rows)

    # 2. 用全部已標記資料訓練最終模型
    Xs, means, scales = standardize_fit(X)
    w, b = fit_logistic(Xs, ys, l2=args.l2)

    sources = {r['source'] for r in rows}
    model_source = next(iter(sources)) if len(sources) == 1 else 'ANY'

    model = {
        'format': 'coldchain_melt_clf_v1',
        'model_type': 'logistic_regression',
        'source': model_source,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'features': FEATURES,
        'means': means,
        'scales': scales,
        'coef': w,
        'intercept': b,
        'threshold': 0.5,
        'l2': args.l2,
        'train_samples': len(rows),
        'class_counts': {'not_melted_0': n0, 'melted_1': n1},
        'loo_accuracy': round(loo_acc, 4),
        'train_files': [r['file'] for r in rows],
    }

    out_path = args.out or (exp_dir / 'melt_model.json')
    out_path.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f'=== 融化二分類模型訓練完成 ===')
    print(f'訓練樣本：{len(rows)} 趟（未融化={n0}，已融化={n1}，來源={model_source}）')
    print(f'留一交叉驗證 (LOOCV) 準確率：{loo_acc * 100:.1f}% ({correct}/{len(rows)})')
    print(f'混淆矩陣：真未融化={tn}，誤報融化={fp}，漏報融化={fn}，真已融化={tp}')
    print('特徵影響權重（正值越大代表越容易導致融化）：')
    for feat, coef in zip(FEATURES, w):
        print(f'  - {FEATURE_ZH[feat]:<18s}: {coef:+.4f}')
    print(f'已輸出模型：{out_path}')
    print('將 melt_model.json 傳到 iPhone，於「即時監測 → AI 預測」載入即可即時判斷融化風險！')


if __name__ == '__main__':
    main()
