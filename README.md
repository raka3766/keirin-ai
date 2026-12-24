# 競輪AI予想

全国の競輪（ガールズ・チャレンジを含む）の全レースを独自AIで評価し、2車単・3連単の買い目を出し、結果が出たら自動で答え合わせをする個人用アプリです。

## 仕組み

```
KEIRIN.JP（開催日程・出走表・詳しい出走表・結果/払戻）
        │  pipeline/kj.py, crawl.py, parse.py
        ▼
data/parsed/*.csv.gz   … 過去の全レース（出走表・着順1〜3着・決まり手・2車単/3連単の払戻）
        │  pipeline/features.py   ← その日より前の結果だけで特徴量を作る
        ▼
着順モデル (pipeline/model.py)
  ・LightGBM を Plackett-Luce 尤度（1〜3着の並び）で学習。出走数（5〜9車）はマスクで扱う
  ・選手の成績（1着・2連対・3連対率、相手の強さを加味したレーティング、決まり手の傾向、クラス、間隔、当場成績）
  ・ライン（同じ地区＝同じラインと推定）: 人数・先行役の有無・ラインの強さ
  ・当日の詳しい出走表: 競走得点・級班・期別・年齢・勝率/連対率・決まり手回数
        │
買い目 (pipeline/strategy.py)
  ・オッズは取得しないため、配当は「AI確率＋過去の払戻」から推定（推定オッズ）
  ・組ごとの確率は「着順モデルの確率」と「推定オッズ」を合わせて補正（strategy.blend。重みは検証で決めて config.json の blend に保存）
  ・補正後の確率×推定オッズ（期待値）と的中確率で買い目を選ぶ。設定はウォークフォワード検証で選定
        ▼
docs/data/pred/YYYY-MM-DD.json → docs/（静的サイト / GitHub Pages）
```

## 自動運用

`.github/workflows/hourly.yml` が `pipeline/daily.py` を実行します（日本時間 8〜24時は30分ごと、それ以外は1時間ごと）。

1. 前日までに終わった開催日の結果・払戻を取り込み（`data/parsed/days.txt` に記録）、採点
2. 今日・明日の出走表と詳しい出走表を取り込み、AIの評価と買い目を公開（発走2分前で固定）
3. 当日の結果が出たレースを採点し、成績を更新

## セットアップ

1. Settings → Pages → Source「Deploy from a branch」、Branch `main` / `/docs`
2. Settings → Actions → General → Workflow permissions「Read and write permissions」

## モデルを作り直す

```bash
pip install -r requirements.txt
cd pipeline
python crawl.py 2026-11 2024-07              # 結果一覧の取得（新しい月から順に。続きから再開可）
python crawl.py 2026-11 2026-09 --detail     # 詳しい出走表つき（直近のみ）
python parse.py                              # 表形式に変換
KEIRIN_SCRATCH=/tmp python train.py 2026-09-01   # ウォークフォワード学習（この日以降はテスト）
KEIRIN_SCRATCH=/tmp python prep.py               # 買い目候補・的中・推定オッズの準備
KEIRIN_SCRATCH=/tmp python choose.py             # 予想タイプの設定選び
KEIRIN_SCRATCH=/tmp python finalize.py           # 成績集計・本番モデル・予想JSON
```

## 注意

- 個人の私的利用のためのアプリです。予想は的中や利益を保証するものではありません。車券の控除率は約25%です。
- オッズを使っていないため、成績は推定オッズではなく実際の払戻で計算しています。
- データ出典: KEIRIN.JP（公益財団法人JKA）。取得はページ間隔を空けて行っています。
