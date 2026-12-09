# 確認済みの事実からイベントの下書きを作る

本文のリライトをAIに頼まず、短い定型文にします。初期版は**確認表を入力する下書き専用**です。収集・公式告知との照合は別工程です。このコマンドはネットワーク、外部AI、DB、GitHub Actions、公開サイトを変更・利用しません。

```sh
python scripts/prepare_event_drafts.py --input verified-events.json --out /tmp/event-draft-review.json
python -m unittest discover -s tests -p 'test_prepare_event_drafts.py'
```

- 入力はJSON配列。入力形式は `examples/event-draft-facts.sample.json` を参照。見本は架空です。
- イベントサイトや観光サイトは発見用。確認者は主催者・会場・自治体などの詳細告知を読み、イベント名・市町・会場・開催日の開始／終了・出典名／出典URL・確認日を記録します。1日だけの開催は開始日と終了日を同じ日にします。未確認の候補には `scheduled` を指定しません。
- 日ごとに分かれた日程を、連続開催として記録しません。同名の候補で日程や会場、参加条件が食い違う場合は両方保留し、確認者が同一イベントか判断します。明示されていない時間・料金・参加条件は空欄にします。
- `drafts[].manual_change` は既存の手動追加形式です。**そのまま本番に投入せず**、出典を再読し、既存DBに同じ催しがないか確認します。公開判定は既存の確認記録・照合・期限ルールを維持します。JSONを生成しても掲載の承認にはなりません。
- `held` は理由を確認してから修正・再実行。確認から7日を超えた記録は掲載候補に出さず、再確認します。サイト本文・画像は取り込みません。

## 試験収集：静岡市公式カレンダー

既存の市公式カレンダー用の読み取り処理を再利用します。Python依存ライブラリは既存の `requirements.txt` を参照。これは手動の少量試験（既定5詳細、最大10）であり、定時実行は設定しません。既存リーダーの robots.txt 確認と取得間隔を維持します。

```sh
python scripts/collect_shizuoka_review_candidates.py --out /tmp/shizuoka-event-candidates.json
```

レポートの `candidates` を確認表に移して、公式詳細ページと突き合わせます。初期状態はすべて `needs_review`、確認日は空欄なので、そのままでは下書きにもなりません。確認できた項目だけ補い、確認日と `scheduled` を設定します。収集時の保留は `source_holds` で確認。失敗した場合も本番DBと公開ページは変わりません。沼津・伊東など、他地域は確認表から先に試せます。地域別の自動収集先は、利用条件と取得動作を確かめたものから個別に追加します。

## 試験収集：沼津と伊東

公式観光一覧から、候補の抽出だけを行います。既定は詳細3件、最大5件、自治体・会場での日程確認が前提です。`needs_review` のままでは下書きになりません。沼津の観光一覧だけでは掲載候補が出ない日があるため、その場合は主催者・会場（例：沼津市民文化センター）の告知を個別に確認します。複数開催日の総合ページや、年がない日付は保留。本文・写真は取得結果に保存しません。

```sh
python scripts/collect_east_review_candidates.py --source numazu --out /tmp/numazu-review.json
python scripts/collect_east_review_candidates.py --source ito --out /tmp/ito-review.json
```

取得制限、リダイレクト、サイト構造の変更が出たら無理に取得を続けません。定時実行や本番データはこの試験の対象外です。
