# 課題管理

課題と仕様は `contras11/Movie-Downloader` の GitHub Issues で管理する。操作には `gh` を使い、書き込み先には `--repo contras11/Movie-Downloader` を指定する。

- 一覧は `gh issue list`、本文とコメントは `gh issue view <番号> --json number,title,body,labels,comments` で確認する。
- 登録を依頼されたら `gh issue create --title "件名" --body-file <本文ファイル>` を使う。
- 親課題との関係はサブIssue、着手を妨げる関係はGitHubの依存関係として登録する。依存先のIssueがすべて閉じたら着手できる。
- コメントやラベル変更は `gh issue comment`、`gh issue edit` を使う。クローズ理由を残す場合は、先にコメントを投稿してから `gh issue close` を実行する。

## Pull requests as a triage surface

**PRs as a request surface: no.**
