# JR遅延LINE通知（手稲〜札幌間）

JR北海道「各駅運行情報」のデータを確認し、**運休・部分運休・遅れ** があれば LINE に送ります。
駅・方面・曜日・時間帯・間隔（1分〜）は、**スマホの設定画面** からいつでも変更できます。

- 同じ内容は繰り返し送りません（遅れが10分以上増えたときだけ再送）
- データが取れない状態が続くと、1日1回「手動で確認して」と送ります
- 費用：GitHub（公開リポジトリなので無料）、LINE（月200通まで無料）

## ファイル

| ファイル | 役割 |
|---|---|
| `index.html` | スマホ用の設定画面（GitHub Pages で表示） |
| `settings.json` | 設定の中身（画面から自動で書き換わる） |
| `check_delay.py` | 遅延をチェックして LINE に送る本体 |
| `.github/workflows/jr-delay.yml` | GitHub で自動実行する設定 |
| `state.json` | 送信済みの記録（自動で作られる） |

---

## セットアップ（最初の1回だけ）

### 1. LINE公式アカウント（自分専用の通知役）を作る

1. https://entry.line.biz/ から「LINE公式アカウントを作成」（個人のLINEアカウントでOK）
2. LINE Official Account Manager の **設定 → Messaging API → 「Messaging APIを利用する」**
   （プロバイダー名は自分の名前などで可）
3. https://developers.line.biz/console/ で今作ったチャネルを開く
4. **「チャネル基本設定」タブ** 一番下の **「あなたのユーザーID」**（U から始まる）をメモ
5. **「Messaging API設定」タブ** 一番下の **「チャネルアクセストークン（長期）」→ 発行** してメモ
6. 同じタブの QR コードを LINE で読み取って **友だち追加**
7. （任意）Official Account Manager の「応答設定」で応答メッセージをオフ

### 2. GitHub に公開リポジトリを作る

1. GitHub で新しいリポジトリを作成（例：`jr-delay-line`、**Public**）
2. このフォルダの中身をすべてアップロード（`.github` フォルダも忘れずに）

> パソコンのブラウザで「Add file → Upload files」にフォルダごとドラッグすると、
> `.github` も含めてアップロードできます。

### 3. LINEの情報を登録する（Secrets）

リポジトリの **Settings → Secrets and variables → Actions → New repository secret** で2つ登録：

| Name | 値 |
|---|---|
| `LINE_CHANNEL_ACCESS_TOKEN` | 手順1-5 のトークン |
| `LINE_USER_ID` | 手順1-4 のユーザーID |

※ Secrets は暗号化され、公開リポジトリでも他人には見えません。

### 4. 設定画面を公開する（GitHub Pages）

1. リポジトリの **Settings → Pages**
2. Source：**Deploy from a branch**、Branch：**main** ／ **/(root)** → Save
3. 1〜2分後、`https://（ユーザー名）.github.io/jr-delay-line/` で設定画面が開けます

### 5. 設定画面用の「鍵」を作る

1. GitHub 右上のアイコン → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**
2. 次のように設定：
   - Token name：`jr-delay-line 設定画面`
   - Expiration：1年など（期限が切れたら作り直して登録し直す）
   - Repository access：**Only select repositories** → `jr-delay-line` だけ選ぶ
   - Permissions → Repository permissions：
     - **Contents**：Read and write（設定の保存に必要）
     - **Actions**：Read and write（「今すぐチェック」に必要）
3. Generate → 表示された `github_pat_…` をコピー

### 6. スマホで設定する

1. スマホで手順4のURLを開く
2. 「はじめに：GitHubの鍵を登録」に手順5の鍵を貼り付けて **鍵を登録**
3. 条件を設定して **保存**
4. **今すぐチェック** を押す → 1分ほどで LINE に結果が届けば完成
5. 共有ボタン →「ホーム画面に追加」でアプリのように使えます

### 7. 確実に起動させる（cron-job.org）

GitHub 自身の定期実行は、混雑時に数時間単位で飛ばされることがあります。
そこで無料サービス **cron-job.org** から30分おきに「起動して」と指示を送ります。

**7-1. 起動専用の鍵を作る**（手順5と同じ画面）

- Token name：`jr_delay_line 起動用`
- Expiration：1年など
- Repository access：Only select repositories → `jr_delay_line`
- Permissions：**Actions** だけを追加して **Read and write**（Contents は不要）
- Generate token → `github_pat_…` をコピー

**7-2. cron-job.org に登録する**（パソコン推奨）

1. https://cron-job.org/ で無料アカウントを作成（メールアドレスで登録）
2. 「CREATE CRONJOB」を押し、次のとおり入力：

| 項目 | 入力する値 |
|---|---|
| Title | `JR遅延チェック起動` |
| URL | `https://api.github.com/repos/shakeourhands19-maker/jr_delay_line/actions/workflows/jr-delay.yml/dispatches` |
| Execution schedule | **Every 30 minutes** |

3. 画面上部の「**ADVANCED**」タブを開いて、次のとおり入力：

| 項目 | 入力する値 |
|---|---|
| Time zone | `Asia/Tokyo` |
| Request method | **POST** |
| Request body | `{"ref":"main","inputs":{"mode":"loop"}}` |

   「Headers」の「ADD」で次の4つを追加（Key と Value）：

| Key | Value |
|---|---|
| `Authorization` | `Bearer github_pat_…`（7-1の鍵。`Bearer` と半角スペースのあとに貼り付け） |
| `Accept` | `application/vnd.github+json` |
| `X-GitHub-Api-Version` | `2022-11-28` |
| `Content-Type` | `application/json` |

4. 「CREATE」で保存
5. 一覧の「TEST RUN」を押して、結果が **204** なら成功
   （GitHub の Actions タブに「workflow_dispatch」の実行が増えます）
   - 401 / 403：鍵の貼り付けミスか、Actions の権限不足
   - 404：URL の打ち間違い
   - 422：Request body の打ち間違い

---

## しくみ

- cron-job.org（予備として GitHub 自身も）が30分おきに起動し、設定した時間帯が近ければ待機、時間帯に入ったら
  **その間ずっと動き続けて、設定した間隔（1分〜）でJRのデータを確認** します
- 1回の起動で動けるのは約6時間です。それより長い時間帯は、終わる直前に自分で次の回を起動します
- 通知するのは、まだ出発駅に来ていない列車だけです（出発駅を出たあとの遅れ・運休は通知しません）
- 設定画面で保存した内容は、動作中でも1分以内に反映されます
- 「今すぐチェック」は時間帯に関係なく、有効な条件をすべて確認して結果（異常なしも含む）を送ります

## 困ったとき

- **「⚠️ JR運行情報を取得できない状態が続いています」が届く**
  → JR側のアクセス制限で GitHub から読めていない可能性があります。Claude に相談してください
- **何も届かない**
  → リポジトリの **Actions** タブで実行履歴を開き、時間帯の最初に実行が始まっているか確認します。
  始まっていなければ cron-job.org の実行履歴（History）でエラーが出ていないか確認します
  （鍵の期限切れなら、作り直して Authorization を差し替え）
- **しばらく使わなかったら止まった**
  → 60日間リポジトリに動きがないと GitHub が定期実行を止めます。
  Actions タブで「Enable workflow」を押してください（設定を保存したり通知が送られたりしていれば止まりません）
- JR北海道のサイト構成が変わると動かなくなる可能性があります
