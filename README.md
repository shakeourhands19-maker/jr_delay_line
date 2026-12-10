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

---

## しくみ

- GitHub が30分おきに起動し、設定した時間帯が近ければ待機、時間帯に入ったら
  **その間ずっと動き続けて、設定した間隔（1分〜）でJRのデータを確認** します
- 1回の起動で動けるのは約6時間です。それより長い時間帯は自動で起動し直します
- 設定画面で保存した内容は、動作中でも1分以内に反映されます
- 「今すぐチェック」は時間帯に関係なく、有効な条件をすべて確認して結果（異常なしも含む）を送ります

## 困ったとき

- **「⚠️ JR運行情報を取得できない状態が続いています」が届く**
  → JR側のアクセス制限で GitHub から読めていない可能性があります。Claude に相談してください
- **何も届かない**
  → リポジトリの **Actions** タブで実行履歴を開き、ログを確認します
- **しばらく使わなかったら止まった**
  → 60日間リポジトリに動きがないと GitHub が定期実行を止めます。
  Actions タブで「Enable workflow」を押してください（設定を保存したり通知が送られたりしていれば止まりません）
- JR北海道のサイト構成が変わると動かなくなる可能性があります
