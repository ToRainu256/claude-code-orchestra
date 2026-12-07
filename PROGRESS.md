# PROGRESS

> Auto-maintained by /checkpointing. Shows the most recent 5 checkpoints (newest first).
> Full checkpoints live in `.claude/checkpoints/` (git-ignored).

## [2026-12-07-072945](.claude/checkpoints/2026-12-07-072945.md)

### 何をしたのか

導入先のプロジェクトで毎セッション読み込まれるテンプレートの指示を削減し、テンプレートを 1.2.0 にした。

- 起動時に読み込まれる量：1,263 行（`AGENTS.md` 382 行 + ルール 881 行）から 199 行（`AGENTS.md` だけ）に減った。`context-loader` が毎タスクでルール 881 行を読み直す処理もなくした。
- ルール 9 個すべてに、厳密な形式の `paths:` を付けた。これでルールは、該当するファイルを読んだときだけ読み込まれる。
- `load_context.py` は、ルールを `read_order` に入れる代わりに索引（`rules.index` / `rules.unscoped` / `warnings`）を返すようにした。
- `AGENTS.md` を書き直して 199 行にした。必須の 15 節と、委譲された実行が守るべき規範はすべて残した。
  - 理由は `TEMPLATE_DESIGN_LOG.md` に、道具の細かい仕様は `.claude/skills/_shared/README.md` に移した。
- `check.sh` に 2 つのゲートを入れた。`AGENTS.md` を 200 行以下に固定するゲートと、全ルールに `paths` があることを確かめるゲート（bash と awk、`LC_ALL=C`）。
- コミットは次の 2 つ。
  - f53d318（ルールのパス指定と context-loader）
  - f483a87（`AGENTS.md`、ゲート、文書、VERSION 1.2.0）

### どういうやり取りをユーザーと行ったのか

- きっかけ：ユーザーが robust-loss-playground に `/orche-install` でテンプレートを導入した。その際に出た `Read(*)` などの警告と、「毎回 200 行を超えて読まれるのはコストだ」という指摘から始まった。
- 計画モードで計画を作り、承認を得た。
- コミットの前に `/team-execute --review-only` と `/checkpointing` を行うこと、レビューの指摘は High・Medium・安く直せる Low までこの PR で直すことを、ユーザーが選んだ。
- 途中で、別の話題として pstack を評価した。ユーザーは「文章はそのまま移してよく、ライセンス上の義務は受け入れる」と判断した。
  - pstack は MIT ライセンス。取り込むなら、著作権表示と許諾文を同梱する必要がある。
  - 取り込みは別 PR で行う。

### どうやったのか

- 本体のチェックアウトにはユーザーの未コミット作業（`.codex/`、`.agents/skills/`）があった。そこで `main` から worktree（`claude-code-orchestra-slim`）を切って作業した。
- Explore エージェント 3 つで調べた範囲は次のとおり。
  - `AGENTS.md` と `.claude/rules/` を参照している箇所
  - 配布の仕組み（SAFE_DIRS、promote、adopt）
- その結果、配布するファイルの一覧を変えない設計にした。これで、各プロジェクトで手動の `adopt` をせずに反映される。
- 実装は、担当ファイルが重ならない 2 つの general-purpose-deep エージェントに並行して任せた。`AGENTS.md` の規範の文言は自分で直した。
- 検証に使ったもの：
  - Codex による read-only のレビューを 2 回（計画と差分）
  - `/team-execute --review-only` による 3 人のレビュアー（セキュリティ・品質・テスト）
  - フルのテストスイート（最終的に 3,007 件が通過）
  - `check.sh`（11/11、2 つのロケール）
  - 一時ディレクトリへのインストール
  - `InstructionsLoaded` フックによる、読み込みの実機確認（1.1.0 は起動時にルール 9 個を読み込み、1.2.0 は 0 個）

### 途中でどういう課題が起こったのか

- Codex が計画をレビューして見つけた問題：
  - `check.sh` から `load_context.py` を呼ぶと、macOS 標準の Python 3.9 で失敗する。
  - ファイルではなく操作がきっかけになるルール（委譲失敗時の上位 tier への切り替え、コミット前の確認、Codex の exit 2 と 3）は `paths` では読み込まれない。
  - 対処：ゲートを bash だけで書き、そうしたルールへの案内を root に残した。
- Codex が差分をレビューして見つけた問題：
  - 「プロジェクトで追加したルールは更新後も残る」という誤った記述があった。
  - `verify_delegation.py` を `--base` なしで使う例のままだと、委譲先がコミットした変更を見落とす。
  - 判断の根拠を「元の依頼」と書いた部分が抜けていた。
  - frontmatter の解析に境界ケースのバグがあった。
- 3 人のレビューで見つかった問題：
  - 解析器とゲートで判定がずれる（改ページ文字、YAML として不正な書き方、ロケールに依存する BOM の扱い）。
  - テスト用のヘルパーが `set -euo pipefail` の下で動いていなかった。
  - `AGENTS.md` にセキュリティと `uv` の規範が足りなかった。
  - 対処：解析器を、確実に解析できる YAML だけを受け付ける作りにし、41 通りの入力でゲート・解析器・テストの読み取りの判定が一致することを固定した。
- 実機確認での問題：
  - セッションのスクラッチパッドの中では Claude Code が `AGENTS.md` もルールも読み込まないため、確認用のディレクトリを `$TMPDIR` の下に移した。
  - `AGENTS.md` は組み込みプラグインが読み込むため、`InstructionsLoaded` フックには記録されない。

### 将来のアクション

1. PR を作り、CI（ubuntu と macos）を通す。GNU find と gawk での動作（シンボリックリンクの循環を含む）は、CI で初めて確認される。
2. マージ後に、オーナーが `launchd.sh promote` を実行して `yes` を入力する。次の定期実行で、各プロジェクトに 1.2.0 が配布される。
3. robust-loss-playground では、テンプレートの導入（未コミット）をコミットするかローカル専用にするまで `waiting-dirty` のままで、1.2.0 は反映されない。
4. 別 PR で、pstack の考え方をそのままの文章で取り込む。
   - 対象：`interrogate`（再現できない指摘は捨てる）、`blast-radius`（根拠の 5 段階）、`thermo-nuclear-review`（自分の監査を終えるまで他人のコメントを読まない）
   - 入れる先：`team-execute`、`troubleshoot`、`fable-advisor`
   - MIT の著作権表示を各スキルのディレクトリに同梱する。`LICENSE-thermos` は取り込む前に読む。
5. 残した改善点：`collect_repo_state.py`（871 行）の分割と、Guardrails の本文をテストで固定すること。
